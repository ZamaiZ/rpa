"""Visible Chromium sessions with optional local profile persistence."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from ..errors import BrowserAutomationError
from ..observability import runlog

VIEWPORT_ENV = "MEGA_RPA_VIEWPORT"
CONTAINER_ENV = "MEGA_RPA_CONTAINER"


def fixed_viewport() -> tuple[int, int] | None:
    """`MEGA_RPA_VIEWPORT=1360x768` pins the page size (Docker/Xvfb). Unset keeps the window-following mode."""
    value = os.environ.get(VIEWPORT_ENV, "").strip().lower()
    if not value:
        return None
    match = re.fullmatch(r"(\d{3,5})x(\d{3,5})", value)
    if match is None:
        raise BrowserAutomationError(f"{VIEWPORT_ENV} deve ter o formato LARGURAxALTURA, por exemplo 1360x768.")
    return int(match.group(1)), int(match.group(2))


def in_container() -> bool:
    return os.environ.get(CONTAINER_ENV) == "1"


def _safe_location(url: str) -> str:
    """Return a browser location without query strings or fragments."""
    try:
        parsed = urlsplit(url)
        if not parsed.scheme or not parsed.hostname:
            return "URL indisponível"
        host = parsed.hostname
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, "", ""))
    except ValueError:
        return "URL indisponível"


def safe_browser_error_detail(error: Exception) -> str:
    """Keep useful Playwright diagnostics while redacting URL secrets."""
    detail = str(error).splitlines()[0] if str(error).strip() else error.__class__.__name__

    def redact_url(match: re.Match[str]) -> str:
        return _safe_location(match.group(0).rstrip(".,);"))

    detail = re.sub(r"https?://[^\s\"'<>]+", redact_url, detail)
    detail = re.sub(
        r"(?i)\b(access_token|refresh_token|token|code|otp|key)=([^&\s]+)",
        r"\1=[redacted]",
        detail,
    )
    return detail[:400]


class BrowserSession:
    """Manage a visible Playwright Chromium session.

    By default, the context is private and ephemeral. A user data directory
    opts into a dedicated persistent Chromium profile.
    """

    def __init__(
        self,
        *,
        headless: bool = False,
        timeout_ms: int = 15_000,
        user_data_dir: Path | None = None,
        maximized: bool = False,
    ) -> None:
        if timeout_ms < 1:
            raise ValueError("timeout_ms precisa ser positivo.")
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.user_data_dir = user_data_dir
        self.maximized = maximized
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    @property
    def page(self) -> Page:
        if self._page is None:
            raise BrowserAutomationError("A sessão do navegador ainda não foi iniciada.")
        return self._page

    @property
    def context(self) -> BrowserContext:
        if self._context is None:
            raise BrowserAutomationError("A sessão do navegador ainda não foi iniciada.")
        return self._context

    def _context_options(self) -> dict[str, object]:
        if not self.maximized:
            return {}
        permissions = ["clipboard-read", "clipboard-write"]
        size = fixed_viewport()
        if size is not None:
            # Linux/Docker: no window to follow, so the canvas size is pinned instead.
            return {
                "viewport": {"width": size[0], "height": size[1]},
                "device_scale_factor": 1,
                "permissions": permissions,
            }
        # The page follows the window, so the remote desktop fills it with no borders.
        return {"no_viewport": True, "permissions": permissions}

    def _launch_args(self) -> list[str]:
        args: list[str] = []
        if in_container():
            args += ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]
        if not self.maximized:
            return args
        # Scale 1 keeps screenshots pixel-compatible whatever the display scaling is.
        size = fixed_viewport()
        if size is not None:
            return args + ["--force-device-scale-factor=1", "--window-position=0,0"]
        # Fullscreen (like F11) drops the tab and address bars, so the canvas size is the same on every run.
        return args + ["--start-fullscreen", "--force-device-scale-factor=1"]

    @property
    def pages(self) -> tuple[Page, ...]:
        if self._context is None:
            raise BrowserAutomationError("A sessão do navegador ainda não foi iniciada.")
        return tuple(page for page in self._context.pages if not page.is_closed())

    def __enter__(self) -> "BrowserSession":
        try:
            self._playwright = sync_playwright().start()
            if self.user_data_dir is not None:
                self.user_data_dir.parent.mkdir(parents=True, exist_ok=True)
                self._context = self._playwright.chromium.launch_persistent_context(
                    str(self.user_data_dir),
                    headless=self.headless,
                    args=self._launch_args(),
                    **self._context_options(),
                )
                pages = self._context.pages
                self._page = pages[0] if pages else self._context.new_page()
            else:
                self._browser = self._playwright.chromium.launch(headless=self.headless, args=self._launch_args())
                self._context = self._browser.new_context(**self._context_options())
                self._page = self._context.new_page()
            runlog.event("navegador:iniciado", headless=self.headless, perfil=str(self.user_data_dir))
            self._context.set_default_timeout(self.timeout_ms)
            self._page.set_default_navigation_timeout(self.timeout_ms)
            return self
        except Exception as exc:
            self.close()
            raise BrowserAutomationError(
                f"Não foi possível iniciar Chromium ({exc.__class__.__name__})."
            ) from exc

    def open(self, url: str) -> Page:
        if not url.startswith("https://"):
            raise BrowserAutomationError("O navegador só pode abrir URLs HTTPS.")
        try:
            runlog.event("navegador:abrir", url=_safe_location(url))
            self.page.goto(url, wait_until="domcontentloaded")
            runlog.event("navegador:aberto", url=_safe_location(self.page.url))
        except Exception as exc:
            page_state = "aba fechada"
            if not self.page.is_closed():
                page_state = f"aba aberta em {_safe_location(self.page.url)}"
            raise BrowserAutomationError(
                f"Não foi possível abrir a página. {page_state}. "
                f"Detalhe: {safe_browser_error_detail(exc)}."
            ) from exc
        return self.page

    def close(self) -> None:
        runlog.event("navegador:fechando")
        for resource in (self._context, self._browser):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()
