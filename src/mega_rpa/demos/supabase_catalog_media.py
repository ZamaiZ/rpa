"""Read-only Supabase SQL Editor demonstration using the visible web UI."""

from __future__ import annotations

import re
import time
from urllib.parse import urlparse

from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError

from ..browser.profile import supabase_profile_directory
from ..browser.session import BrowserSession, safe_browser_error_detail
from ..errors import BrowserAutomationError


PROJECT_REF = "ekyotpmujqihchuwvppl"
PROJECT_URL = (
    "https://supabase.com/dashboard/project/ekyotpmujqihchuwvppl/"
    "editor/17801?schema=public"
)
QUERY = "SELECT id, path, poster_path, name FROM public.catalog_media LIMIT 20;"
_QUERY_EDITOR_KEYWORDS = ("sql", "query", "editor", "code")


def _visible(locator: Locator) -> list[Locator]:
    return [locator.nth(index) for index in range(locator.count()) if locator.nth(index).is_visible()]


def _single_visible(locator: Locator, description: str) -> Locator:
    matches = _visible(locator)
    if len(matches) != 1:
        raise BrowserAutomationError(
            f"Esperava um único controle visível para {description}; encontrei {len(matches)}."
        )
    return matches[0]


def _announce_manual_login() -> None:
    print(
        "Conclua o login pelo GitHub e aprove o MFA no aplicativo móvel. "
        "A demo continuará automaticamente quando o painel do projeto retornar ao Chromium."
    )


def _is_project_route(page: Page) -> bool:
    if page.is_closed():
        return False
    parsed = urlparse(page.url)
    expected_prefix = f"/dashboard/project/{PROJECT_REF}/"
    return (
        parsed.scheme == "https"
        and parsed.hostname == "supabase.com"
        and parsed.path.startswith(expected_prefix)
    )


def _safe_page_location(page: Page) -> str:
    if page.is_closed():
        return "aba fechada"
    parsed = urlparse(page.url)
    if not parsed.hostname:
        return "URL indisponível"
    return f"{parsed.hostname}{parsed.path}"


def _verify_project_page(page: Page) -> None:
    if page.is_closed():
        raise BrowserAutomationError(
            "A aba do Chromium foi fechada durante a autenticação. Nenhuma consulta foi enviada."
        )
    if not _is_project_route(page):
        current_location = _safe_page_location(page)
        raise BrowserAutomationError(
            "A aba autenticada não está no projeto Supabase esperado. "
            f"Página atual: {current_location}. Nenhuma consulta foi enviada."
        )


def _sql_editor_navigation(page: Page, *, wait_timeout_ms: int = 10_000) -> Locator:
    navigation = page.get_by_role("link", name="SQL Editor", exact=True)
    if wait_timeout_ms:
        try:
            navigation.first.wait_for(state="visible", timeout=wait_timeout_ms)
        except PlaywrightTimeoutError:
            navigation = page.get_by_text("SQL Editor", exact=True)
    elif not _visible(navigation):
        navigation = page.get_by_text("SQL Editor", exact=True)
    return navigation


def _has_authenticated_project_access(page: Page, *, wait_timeout_ms: int = 0) -> bool:
    if not _is_project_route(page):
        return False

    navigation = _sql_editor_navigation(page, wait_timeout_ms=wait_timeout_ms)
    return len(_visible(navigation)) == 1


def _find_authenticated_project_page(
    session: BrowserSession,
    preferred_page: Page,
    *,
    wait_timeout_ms: int = 0,
) -> Page | None:
    pages = list(session.pages)
    ordered_pages = ([preferred_page] if preferred_page in pages else []) + [
        page for page in pages if page is not preferred_page
    ]
    authenticated = [
        page
        for page in ordered_pages
        if _has_authenticated_project_access(page, wait_timeout_ms=wait_timeout_ms)
    ]
    if preferred_page in authenticated:
        return preferred_page
    if len(authenticated) == 1:
        return authenticated[0]
    if len(authenticated) > 1:
        locations = ", ".join(_safe_page_location(page) for page in authenticated)
        raise BrowserAutomationError(
            f"Encontrei várias abas autenticadas para o projeto: {locations}. "
            "Nenhuma consulta foi enviada."
        )
    return None


def _wait_for_authenticated_project_page(
    session: BrowserSession,
    preferred_page: Page,
    *,
    timeout_seconds: int = 300,
) -> Page:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        page = _find_authenticated_project_page(session, preferred_page)
        if page is not None:
            page.bring_to_front()
            return page
        time.sleep(0.5)

    locations = ", ".join(_safe_page_location(page) for page in session.pages) or "nenhuma aba aberta"
    raise BrowserAutomationError(
        f"O retorno do GitHub/MFA ao projeto não foi detectado em {timeout_seconds} segundos. "
        f"Abas abertas: {locations}. Nenhuma consulta foi enviada."
    )


def _open_sql_editor(page: Page) -> None:
    navigation = _sql_editor_navigation(page)
    _single_visible(navigation, "navegação SQL Editor").click()


def _start_new_query_if_available(page: Page) -> bool:
    label = re.compile(r"new query", re.IGNORECASE)
    candidates = page.get_by_role("button", name=label)
    if not _visible(candidates):
        candidates = page.get_by_role("link", name=label)
    matches = _visible(candidates)
    if len(matches) > 1:
        raise BrowserAutomationError("Há mais de uma ação visível para criar uma consulta nova.")
    if not matches:
        return False
    matches[0].click()
    return True


def _dismiss_snippets_notice(page: Page) -> None:
    understood = page.get_by_role("button", name="Understood", exact=True)
    try:
        understood.first.wait_for(state="visible", timeout=2_000)
    except PlaywrightTimeoutError:
        return

    matches = _visible(understood)
    if len(matches) != 1:
        raise BrowserAutomationError(
            f"Esperava um único botão visível 'Understood'; encontrei {len(matches)}."
        )
    matches[0].click()
    try:
        matches[0].wait_for(state="hidden", timeout=5_000)
    except PlaywrightTimeoutError as exc:
        raise BrowserAutomationError(
            "O aviso de snippets continuou aberto após clicar em 'Understood'."
        ) from exc


def _wait_for_editor_surface(page: Page) -> None:
    surface = page.locator(
        '.view-lines, .cm-editor, .monaco-editor, [contenteditable="true"], '
        '[aria-label*="sql" i], [aria-label*="query" i], textarea'
    )
    try:
        surface.first.wait_for(state="visible", timeout=15_000)
    except Exception as exc:
        details = "; ".join(_describe_editors(page)) or "nenhum controle editável acessível"
        raise BrowserAutomationError(
            f"O editor do SQL Editor não apareceu. Controles encontrados: {details}."
        ) from exc


def _describe_editors(page: Page) -> list[str]:
    descriptions: list[str] = []
    candidates = page.locator(
        'textarea, [contenteditable="true"], [role="textbox"], .view-lines'
    )
    for index in range(candidates.count()):
        candidate = candidates.nth(index)
        if not candidate.is_visible():
            continue
        labels = [
            candidate.get_attribute("aria-label"),
            candidate.get_attribute("placeholder"),
            candidate.get_attribute("title"),
            candidate.get_attribute("data-testid"),
            candidate.get_attribute("class"),
        ]
        label = " / ".join(value.strip() for value in labels if value and value.strip())
        descriptions.append(label or f"controle editável {index + 1} sem rótulo acessível")
    return descriptions


def _find_query_editor(page: Page) -> tuple[Locator, str]:
    monaco_editors = _visible(page.locator(".view-lines"))
    if len(monaco_editors) == 1:
        return monaco_editors[0], "editor Monaco (.view-lines)"
    if len(monaco_editors) > 1:
        raise BrowserAutomationError(
            f"Encontrei {len(monaco_editors)} áreas Monaco visíveis; nenhuma recebeu a consulta."
        )

    candidates = page.locator('textarea, [contenteditable="true"], [role="textbox"]')
    visible = _visible(candidates)
    named: list[tuple[Locator, str]] = []
    contenteditable: list[tuple[Locator, str]] = []
    for index, candidate in enumerate(visible):
        labels = [
            candidate.get_attribute("aria-label"),
            candidate.get_attribute("placeholder"),
            candidate.get_attribute("title"),
            candidate.get_attribute("data-testid"),
        ]
        label = " / ".join(value.strip() for value in labels if value and value.strip())
        normalized = label.lower()
        if any(keyword in normalized for keyword in _QUERY_EDITOR_KEYWORDS):
            named.append((candidate, label))
        if candidate.get_attribute("contenteditable") == "true":
            contenteditable.append((candidate, label or f"contenteditable {index + 1}"))

    if len(named) == 1:
        return named[0]
    if len(named) > 1:
        raise BrowserAutomationError("Encontrei vários editores candidatos; nenhum recebeu a consulta.")
    if len(contenteditable) == 1:
        return contenteditable[0]
    if len(visible) == 1:
        return visible[0], "único controle editável visível"

    details = "; ".join(_describe_editors(page)) or "nenhum controle editável acessível"
    raise BrowserAutomationError(
        "Não identifiquei um editor SQL único no DOM. Nenhuma consulta foi enviada. "
        f"Controles encontrados: {details}."
    )


def _read_editor_value(editor: Locator) -> str:
    return str(
        editor.evaluate(
            "element => ('value' in element ? element.value : (element.innerText || element.textContent || ''))"
        )
    )


def _normalize_editor_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _fill_query(page: Page, new_query_created: bool) -> None:
    editor, editor_label = _find_query_editor(page)
    current_value = _read_editor_value(editor)
    if _normalize_editor_text(current_value) and not new_query_created:
        raise BrowserAutomationError(
            "O editor já contém uma consulta e não foi possível criar uma nova. "
            "O conteúdo existente foi preservado; nada foi executado."
        )
    try:
        if editor_label == "editor Monaco (.view-lines)":
            editor.click()
            page.keyboard.press("Control+A")
            page.keyboard.type(QUERY)
        else:
            editor.fill(QUERY)
        if _normalize_editor_text(_read_editor_value(editor)) != _normalize_editor_text(QUERY):
            raise BrowserAutomationError("O editor não confirmou o texto completo da consulta.")
    except BrowserAutomationError:
        raise
    except Exception as exc:
        raise BrowserAutomationError(
            f"Não consegui preencher o editor SQL identificado como {editor_label} ({exc.__class__.__name__})."
        ) from exc


def _run_read_query(page: Page) -> None:
    run_button = page.get_by_test_id("sql-run-button")
    if not _visible(run_button):
        run_button = page.get_by_role(
            "button", name=re.compile(r"^run(?:\s+query)?$", re.IGNORECASE)
        )
    _single_visible(run_button, "botão Run").click()

    results_tab = page.get_by_role("tab", name=re.compile(r"^results$", re.IGNORECASE))
    matches = _visible(results_tab)
    if matches:
        if len(matches) != 1:
            raise BrowserAutomationError("A aba de resultados está ambígua; confira o navegador manualmente.")
        matches[0].click()

    cells = page.get_by_role("gridcell")
    try:
        cells.first.wait_for(state="visible", timeout=15_000)
    except PlaywrightTimeoutError as exc:
        raise BrowserAutomationError(
            "A consulta foi enviada, mas não confirmei células na grade de resultados. "
            "Ela não será repetida automaticamente; confira o navegador."
        ) from exc


def run_demo() -> None:
    """Open the Supabase dashboard, wait for manual auth, then run one SELECT."""
    profile_directory = supabase_profile_directory()
    print("Abrindo Chromium isolado com perfil local persistente para a sessão Supabase.")
    with BrowserSession(headless=False, user_data_dir=profile_directory) as session:
        try:
            page = session.open(PROJECT_URL)
            authenticated_page = _find_authenticated_project_page(
                session,
                page,
                wait_timeout_ms=10_000,
            )
            if authenticated_page is not None:
                page = authenticated_page
                print("Sessão Supabase restaurada do perfil local; login dispensado.")
            else:
                _announce_manual_login()
                page = _wait_for_authenticated_project_page(session, page)
            # Keep the project tab whether its session was restored or newly authenticated.
            # Re-navigating here can abort the authenticated dashboard load.
            _verify_project_page(page)
            _open_sql_editor(page)
            new_query_created = _start_new_query_if_available(page)
            _dismiss_snippets_notice(page)
            _wait_for_editor_surface(page)
            _fill_query(page, new_query_created)
            print(f"Executando somente: {QUERY}")
            _run_read_query(page)
            print("Consulta confirmada no navegador; nenhum resultado foi copiado para logs ou arquivos.")
            try:
                input("Confira os registros na janela do Chromium. Pressione Enter para fechar a sessão. ")
            except EOFError:
                print("Sem terminal interativo; fechando a sessão do navegador.")
        except Exception as exc:
            print(
                "A automação parou antes de confirmar a conclusão. "
                f"Detalhe: {safe_browser_error_detail(exc)}"
            )
            print("A janela permanecerá aberta para inspeção até você pressionar Enter.")
            try:
                input("Depois de conferir a janela e a mensagem de erro, pressione Enter para fechar. ")
            except EOFError:
                print("Sem terminal interativo; fechando a sessão do navegador.")
            raise
    print("Perfil Supabase preservado no LocalAppData até expirar ou ser removido pelo comando de limpeza.")
