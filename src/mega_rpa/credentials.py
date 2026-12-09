"""Login credentials from the environment or a local, Git-ignored .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ConfigurationError


_NAMES = ("MEGA_PORTAL_USER", "MEGA_PORTAL_PASSWORD", "MEGA_APP_USER", "MEGA_APP_PASSWORD")


@dataclass(frozen=True, slots=True)
class Login:
    user: str
    password: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Credentials:
    portal: Login
    app: Login


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def missing_credentials(env_file: Path) -> list[str]:
    values = _read_env_file(env_file)
    return [name for name in _NAMES if not (os.environ.get(name) or values.get(name))]


def load_credentials(env_file: Path) -> Credentials:
    missing = missing_credentials(env_file)
    if missing:
        raise ConfigurationError(f"Preencha no arquivo .env: {', '.join(missing)}.")
    values = _read_env_file(env_file)
    portal_user, portal_password, app_user, app_password = (
        os.environ.get(name) or values[name] for name in _NAMES
    )
    return Credentials(Login(portal_user, portal_password), Login(app_user, app_password))
