"""Paths for local, dedicated browser profiles."""

from __future__ import annotations

import os
from pathlib import Path

from ..errors import BrowserAutomationError


def _is_link_or_junction(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or (is_junction is not None and is_junction())


def supabase_profile_directory() -> Path:
    """Return the dedicated Supabase Chromium profile under Windows LocalAppData."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise BrowserAutomationError(
            "A variável LOCALAPPDATA não está definida; o perfil não será salvo no workspace."
        )

    base = Path(local_app_data)
    if not base.is_absolute():
        raise BrowserAutomationError(
            "LOCALAPPDATA precisa apontar para um caminho absoluto; o perfil não será criado."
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
            "A pasta local Markinvest não está diretamente dentro de LOCALAPPDATA; o perfil não será usado."
        )

    profile_directory = resolved_app_directory / "SupabaseBrowserProfile"
    resolved_profile_directory = profile_directory.resolve()
    if (
        _is_link_or_junction(profile_directory)
        or resolved_profile_directory != profile_directory
        or resolved_profile_directory.parent != resolved_app_directory
    ):
        raise BrowserAutomationError(
            "A pasta do perfil aponta para outro local; o perfil não será usado nem removido."
        )
    return profile_directory
