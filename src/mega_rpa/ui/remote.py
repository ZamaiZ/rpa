"""Remote access for the panel: optional authentication and the noVNC view of the robot's browser.

Authentication is off by default (the panel then only answers to localhost). On a server set
`MEGA_RPA_AUTH` to one of:

- `basic`: HTTP Basic with `MEGA_RPA_AUTH_USER` and `MEGA_RPA_AUTH_PASSWORD`. Use it behind HTTPS only.
- `cloudflare`: checks the `Cf-Access-Jwt-Assertion` header that Cloudflare Access adds, with
  `MEGA_RPA_CF_TEAM_DOMAIN` (for example `empresa.cloudflareaccess.com`) and `MEGA_RPA_CF_AUD`.

A mode that is set but incomplete stops the panel from starting: it never falls back to open access.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles

from ..errors import ConfigurationError

AUTH_ENV = "MEGA_RPA_AUTH"
NOVNC_ENV = "MEGA_RPA_NOVNC"  # host:port of websockify, for example 127.0.0.1:6080
NOVNC_DIR_ENV = "MEGA_RPA_NOVNC_DIR"  # static noVNC client, for example /usr/share/novnc
VNC_URL = "/vnc/vnc.html?path=vnc/websockify&autoconnect=1&resize=scale&reconnect=1"


class Authenticator:
    """Decides from the request headers whether the caller may use the panel."""

    realm = "Mega RPA"

    def __init__(self, check: Callable[[Mapping[str, str]], bool], challenge: bool) -> None:
        self._check = check
        self.challenge = challenge  # True: answer 401 with WWW-Authenticate so browsers ask for the password

    def allows(self, headers: Mapping[str, str]) -> bool:
        try:
            return bool(self._check(headers))
        except Exception:  # noqa: BLE001  any doubt means no
            return False


def _basic(user: str, password: str) -> Authenticator:
    expected = f"{user}:{password}".encode("utf-8")

    def check(headers: Mapping[str, str]) -> bool:
        scheme, _, value = (headers.get("authorization") or "").partition(" ")
        if scheme.lower() != "basic":
            return False
        return hmac.compare_digest(base64.b64decode(value.strip(), validate=True), expected)

    return Authenticator(check, challenge=True)


def _cloudflare(team_domain: str, audience: str, key_for: Callable[[str], object] | None = None) -> Authenticator:
    import jwt  # PyJWT, imported only when this mode is on

    issuer = f"https://{team_domain}"
    client = None if key_for is not None else jwt.PyJWKClient(f"{issuer}/cdn-cgi/access/certs", cache_keys=True)

    def check(headers: Mapping[str, str]) -> bool:
        token = headers.get("cf-access-jwt-assertion") or ""
        if not token:
            return False
        key = key_for(token) if key_for is not None else client.get_signing_key_from_jwt(token).key
        jwt.decode(token, key, algorithms=["RS256"], audience=audience, issuer=issuer,
                   options={"require": ["exp", "aud", "iss"]})
        return True

    return Authenticator(check, challenge=False)


def build_authenticator(env: Mapping[str, str] | None = None, key_for: Callable[[str], object] | None = None) -> Authenticator | None:
    env = os.environ if env is None else env
    mode = (env.get(AUTH_ENV) or "").strip().lower()
    if not mode:
        return None
    if mode == "basic":
        user, password = env.get("MEGA_RPA_AUTH_USER", ""), env.get("MEGA_RPA_AUTH_PASSWORD", "")
        if not user or len(password) < 12:
            raise ConfigurationError(
                "MEGA_RPA_AUTH=basic exige MEGA_RPA_AUTH_USER e MEGA_RPA_AUTH_PASSWORD com 12 caracteres ou mais."
            )
        return _basic(user, password)
    if mode == "cloudflare":
        team, audience = env.get("MEGA_RPA_CF_TEAM_DOMAIN", "").strip(), env.get("MEGA_RPA_CF_AUD", "").strip()
        if not team or not audience:
            raise ConfigurationError("MEGA_RPA_AUTH=cloudflare exige MEGA_RPA_CF_TEAM_DOMAIN e MEGA_RPA_CF_AUD.")
        return _cloudflare(team, audience, key_for)
    raise ConfigurationError("MEGA_RPA_AUTH deve ser vazio, basic ou cloudflare.")


def novnc_target(env: Mapping[str, str] | None = None) -> tuple[str, Path] | None:
    """(websockify address, static client folder) when the noVNC view is available."""
    env = os.environ if env is None else env
    target, folder = (env.get(NOVNC_ENV) or "").strip(), (env.get(NOVNC_DIR_ENV) or "").strip()
    if target and folder and Path(folder).is_dir():
        return target, Path(folder)
    return None


def register_vnc(
    app: FastAPI,
    *,
    host_allowed: Callable[[Mapping[str, str]], bool],
    origin_allowed: Callable[[str], bool],
    authenticator: Authenticator | None,
) -> str | None:
    """Serve the noVNC client at /vnc and proxy its WebSocket, behind the same host and login checks."""
    found = novnc_target()
    if found is None:
        return None
    target, folder = found

    @app.websocket("/vnc/websockify")
    async def vnc_socket(socket: WebSocket) -> None:
        headers = socket.headers
        origin = headers.get("origin")
        if not host_allowed(headers) or (authenticator and not authenticator.allows(headers)) or not (
            origin is None or origin_allowed(urlparse(origin).hostname or "")
        ):
            await socket.close(code=1008)
            return
        import websockets

        offered = [item.strip() for item in (headers.get("sec-websocket-protocol") or "").split(",") if item.strip()]
        try:
            upstream = await websockets.connect(f"ws://{target}/websockify", subprotocols=["binary"], max_size=None)
        except OSError:
            await socket.close(code=1011)
            return
        await socket.accept(subprotocol="binary" if "binary" in offered else None)

        async def forward_up() -> None:
            while True:
                message = await socket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                data = message.get("bytes") if message.get("bytes") is not None else message.get("text")
                if data is not None:
                    await upstream.send(data)

        async def forward_down() -> None:
            async for data in upstream:
                if isinstance(data, bytes):
                    await socket.send_bytes(data)
                else:
                    await socket.send_text(data)

        tasks = [asyncio.create_task(forward_up()), asyncio.create_task(forward_down())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await upstream.close()
            try:
                await socket.close()
            except RuntimeError:
                pass

    app.mount("/vnc", StaticFiles(directory=folder), name="novnc")
    return VNC_URL
