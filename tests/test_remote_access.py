"""Panel authentication (basic and Cloudflare Access) and the noVNC proxy."""

import asyncio
import base64
import json
import threading
import time

import pytest
from starlette.websockets import WebSocketDisconnect
from fastapi.testclient import TestClient

from mega_rpa.errors import ConfigurationError
from mega_rpa.ui import remote
from mega_rpa.ui.server import create_app

PASSWORD = "uma-senha-bem-longa"
LOCAL = {"host": "localhost"}  # TestClient WebSockets ignore base_url


def _basic(user="ana", password=PASSWORD):
    return {"authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


def _app(tmp_path, monkeypatch, **env):
    (tmp_path / "config.local.json").write_text(
        json.dumps({"paths": {"data_dir": ".local"}, "orion": {"download_dir": "dl"}}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    for name in ("MEGA_RPA_AUTH", "MEGA_RPA_NOVNC", "MEGA_RPA_NOVNC_DIR"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return create_app(tmp_path)


def _basic_env():
    return {"MEGA_RPA_AUTH": "basic", "MEGA_RPA_AUTH_USER": "ana", "MEGA_RPA_AUTH_PASSWORD": PASSWORD}


# -- basic ---------------------------------------------------------------------
def test_no_auth_configured_keeps_panel_open_on_localhost(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch), base_url="http://localhost")
    assert client.get("/api/estado").status_code == 200
    assert client.get("/api/estado").json()["tela_remota"] is None


def test_basic_requires_login(tmp_path, monkeypatch):
    client = TestClient(_app(tmp_path, monkeypatch, **_basic_env()), base_url="http://localhost")
    denied = client.get("/api/estado")
    assert denied.status_code == 401 and "Basic" in denied.headers["www-authenticate"]
    assert client.get("/api/estado", headers=_basic(password="outra-senha-errada")).status_code == 401
    assert client.get("/api/estado", headers={"authorization": "Basic %%%"}).status_code == 401
    assert client.get("/api/estado", headers=_basic()).status_code == 200
    assert client.get("/api/arquivo?caminho=x.png").status_code == 401
    assert client.get("/healthz").status_code == 200


def test_basic_without_strong_password_does_not_start(tmp_path, monkeypatch):
    with pytest.raises(ConfigurationError):
        _app(tmp_path, monkeypatch, MEGA_RPA_AUTH="basic", MEGA_RPA_AUTH_USER="ana", MEGA_RPA_AUTH_PASSWORD="curta")


def test_unknown_mode_does_not_start(tmp_path, monkeypatch):
    with pytest.raises(ConfigurationError):
        _app(tmp_path, monkeypatch, MEGA_RPA_AUTH="talvez")


# -- Cloudflare Access ----------------------------------------------------------
def _token(key, **claims):
    import jwt

    now = int(time.time())
    payload = {"aud": "AUD123", "iss": "https://time.cloudflareaccess.com", "exp": now + 300, **claims}
    return jwt.encode(payload, key, algorithm="RS256")


def test_cloudflare_token_checks():
    from cryptography.hazmat.primitives.asymmetric import rsa

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    env = {"MEGA_RPA_AUTH": "cloudflare", "MEGA_RPA_CF_TEAM_DOMAIN": "time.cloudflareaccess.com",
           "MEGA_RPA_CF_AUD": "AUD123"}
    check = remote.build_authenticator(env, key_for=lambda token: private.public_key())
    header = "cf-access-jwt-assertion"
    assert check.allows({header: _token(private)})
    assert not check.allows({})
    assert not check.allows({header: "lixo"})
    assert not check.allows({header: _token(other)})  # signed by another key
    assert not check.allows({header: _token(private, aud="OUTRO")})
    assert not check.allows({header: _token(private, iss="https://falso.example")})
    assert not check.allows({header: _token(private, exp=int(time.time()) - 10)})


def test_cloudflare_needs_both_settings():
    with pytest.raises(ConfigurationError):
        remote.build_authenticator({"MEGA_RPA_AUTH": "cloudflare", "MEGA_RPA_CF_TEAM_DOMAIN": "x"})


# -- noVNC proxy -----------------------------------------------------------------
@pytest.fixture
def echo_server():
    """A stand-in for websockify: echoes every message back."""
    import websockets

    state: dict = {}
    ready = threading.Event()

    async def handler(connection):
        async for message in connection:
            await connection.send(message)

    async def run():
        async with websockets.serve(handler, "127.0.0.1", 0, subprotocols=["binary"]) as server:
            state["port"] = server.sockets[0].getsockname()[1]
            state["stop"] = asyncio.Event()
            state["loop"] = asyncio.get_running_loop()
            ready.set()
            await state["stop"].wait()

    thread = threading.Thread(target=lambda: asyncio.run(run()), daemon=True)
    thread.start()
    assert ready.wait(10)
    yield state["port"]
    state["loop"].call_soon_threadsafe(state["stop"].set)


def test_vnc_page_and_socket_need_login(tmp_path, monkeypatch, echo_server):
    (tmp_path / "novnc").mkdir()
    (tmp_path / "novnc" / "vnc.html").write_text("<html>novnc</html>", encoding="utf-8")
    app = _app(
        tmp_path, monkeypatch, **_basic_env(),
        MEGA_RPA_NOVNC=f"127.0.0.1:{echo_server}", MEGA_RPA_NOVNC_DIR=str(tmp_path / "novnc"),
    )
    client = TestClient(app, base_url="http://localhost")
    assert client.get("/vnc/vnc.html").status_code == 401
    assert "novnc" in client.get("/vnc/vnc.html", headers=_basic()).text
    assert client.get("/api/estado", headers=_basic()).json()["tela_remota"].startswith("/vnc/vnc.html")

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/vnc/websockify", subprotocols=["binary"], headers=LOCAL) as socket:
            socket.receive_bytes()
    with pytest.raises(WebSocketDisconnect):  # foreign page trying to reuse the login
        with client.websocket_connect(
            "/vnc/websockify", subprotocols=["binary"], headers={**LOCAL, **_basic(), "origin": "https://mau.example"}
        ) as socket:
            socket.receive_bytes()

    with client.websocket_connect("/vnc/websockify", subprotocols=["binary"], headers={**LOCAL, **_basic()}) as socket:
        socket.send_bytes(b"RFB 003.008\n")
        assert socket.receive_bytes() == b"RFB 003.008\n"
