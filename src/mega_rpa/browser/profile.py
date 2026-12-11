"""Paths for local, dedicated browser profiles."""

from __future__ import annotations

import os
from pathlib import Path

from ..errors import BrowserAutomationError


def _is_link_or_junction(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or (is_junction is not None and is_junction())


PROFILE_ENV = "MEGA_RPA_PROFILE_DIR"


def _profile_base() -> tuple[Path, str]:
    """The folder that holds `Markinvest/OrionBrowserProfile`, and the variable it came from."""
    override = os.environ.get(PROFILE_ENV)
    if override:
        return Path(override), PROFILE_ENV
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            raise BrowserAutomationError(
                "A variável LOCALAPPDATA não está definida; o perfil não será salvo no workspace."
            )
        return Path(local_app_data), "LOCALAPPDATA"
    data_home = os.environ.get("XDG_DATA_HOME")
    return (Path(data_home) if data_home else Path.home() / ".local" / "share"), "XDG_DATA_HOME"


def orion_profile_directory() -> Path:
    """Return the dedicated Orion Chromium profile (LocalAppData on Windows, XDG data home on Linux)."""
    base, source = _profile_base()
    if not base.is_absolute():
        raise BrowserAutomationError(
            f"{source} precisa apontar para um caminho absoluto; o perfil não será criado."
        )
    base = base.resolve()

    app_directory = base / "Markinvest"
    resolved_app_directory = app_directory.resolve()
    if (
        _is_link_or_junction(app_directory)
        or resolved_app_directory != app_directory
        or resolved_app_directory.parent != base
    ):
        raise BrowserAutomationError(
            f"A pasta local Markinvest não está diretamente dentro de {source}; o perfil não será usado."
        )

    profile_directory = resolved_app_directory / "OrionBrowserProfile"
    resolved_profile_directory = profile_directory.resolve()
    if (
        _is_link_or_junction(profile_directory)
        or resolved_profile_directory != profile_directory
        or resolved_profile_directory.parent != resolved_app_directory
    ):
        raise BrowserAutomationError(
            "A pasta do perfil aponta para outro local; o perfil não será usado."
        )
    return profile_directory
