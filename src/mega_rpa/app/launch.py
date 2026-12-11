"""Command `lancar`: a queue of measurements, from the Follow-Up to the export "Sim".

The Follow-Up downloads and checks the candidates; each approved one then goes
through Medições, Documentos and CPAG. A known exception is recorded and the queue
goes on. Anything unrecognised stops: the browser stays open and "r" reloads the
screen code and resumes at that step. A click that writes in Mega is recorded
before it happens and is never repeated; without certainty the run stays uncertain.
"""

from __future__ import annotations

import time

import csv
import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..adapters.mega.actionlog import ActionLog
from ..adapters.mega import follow_up as flow
from ..adapters.mega import forms, invoices, measurements, payment, save_dialog, vision, winocr
from ..adapters.mega import screen as screen_module
from ..adapters.mega.login import launch_mega, mega_login, portal_login
from ..browser.downloads import DownloadCollector
from ..browser.profile import orion_profile_directory
from ..browser.session import BrowserSession, safe_browser_error_detail
from ..config import AppConfig
from ..credentials import load_credentials
from ..documents.review import Review, review_folder
from ..domain.models import ErrorCategory, RunMode, RunStatus
from ..observability import runlog
from ..errors import (
    AccountMissing,
    BusinessException,
    ConfigurationError,
    Divergence,
    DuplicateRunError,
    OperatorException,
    ScreenError,
)
from ..persistence.ledger import RunLedger, make_idempotency_key
from . import control
from .follow_up import _period, _Recorder


REHEARSAL_END = "itens"
ATTEMPTS = 5  # tries of a step before asking the operator


@dataclass(frozen=True)
class Step:
    name: str
    run: Callable  # (screen, entry) or, for a write, (screen, entry, before_click)
    check: Callable | None = None  # set only for steps that write in Mega


@dataclass
class State:
    entry: object | None = None
    run_id: str | None = None
    done: set[str] = field(default_factory=set)
    intended: set[str] = field(default_factory=set)
    finished: bool = False  # result recorded; only the windows are left to close


# Operator decision (09/12): Documento > Itens > Observações > Anexos > CPAG > Parcelas without
# clicking the note's Confirmar in between. Turn on only if Mega refuses Anexos/CPAG on an unsaved note.
SAVE_BEFORE_ATTACH = False


def steps() -> list[Step]:
    """Looked up at call time so that reloaded modules are used."""
    save = [Step("gravar_nota", invoices.save_note, invoices.note_saved)] if SAVE_BEFORE_ATTACH else []
    return [
        Step("medicoes", measurements.read_justification),
        Step("documentos", invoices.check_documents),
        Step("inserir", invoices.insert_note),
        Step("itens", invoices.receive_items),
        *save,
        Step("observacoes", invoices.write_observations),
        Step("anexos", invoices.attach_files, invoices.files_attached),
        Step("cpag", payment.open_export),
        Step("parcelas", payment.instalment),
        Step("pagamento", payment.payment_data),
        Step("pergunta", payment.ask_export),
        Step("exportar", payment.export, payment.read_result),
    ]


def run_steps(
    screen, state: State, sequence: list[Step], ledger: RunLedger, *, until: str | None = None,
    record=lambda name: None,
) -> None:
    for step in sequence:
        if step.name not in state.done:
            control.raise_if_stopped()
            print(f"Etapa: {step.name}")
            runlog.set_context(etapa=step.name, tentativa=None)
            screen.stage = step.name
            with runlog.span("etapa", category=f"etapa {step.name}", escreve=step.check is not None):
                _run_step(screen, state, step, ledger)
            state.done.add(step.name)
            record(step.name)
            runlog.event("etapa:registrada", etapa=step.name, concluidas=sorted(state.done))
        if step.name == until:
            return


def _run_step(screen, state: State, step: Step, ledger: RunLedger) -> None:
    """Run a step, trying again by itself after a screen error.

    Once a click that writes in Mega was made, nothing is retried: the operator decides.
    """
    attempt = 0
    while attempt < ATTEMPTS:
        attempt += 1
        if step.name not in state.intended:
            control.raise_if_stopped()
        runlog.set_context(tentativa=attempt)
        attempt_started = time.monotonic()
        runlog.event("tentativa:inicio", de=ATTEMPTS, ja_gravou=step.name in state.intended)
        try:
            if step.check is None:
                step.run(screen, state.entry)
            else:
                if step.name not in state.intended:
                    step.run(screen, state.entry, lambda: _intend(ledger, state, step.name))
                step.check(screen, state.entry)
                ledger.record_stage(state.run_id, f"confirmado_{step.name}")
            runlog.event("tentativa:ok", n=attempt)
            return
        except Divergence as exc:  # a doubt, not a failure: the operator decides, no attempt is used
            runlog.warn("divergencia", tipo=exc.kind, campo=exc.campo, esperado=exc.esperado, lido=exc.lido)
            _decide(state, exc)
            attempt -= 1
        except BusinessException as exc:  # a business reason does not change by trying again
            runlog.error("tentativa:negocio", exc, n=attempt)
            raise
        except ScreenError as exc:
            final = attempt == ATTEMPTS or step.name in state.intended
            runlog.error("tentativa:falhou", exc, n=attempt, desiste=final)
            screen.save_failure(f"etapa-{step.name}-t{attempt}")
            if final:
                raise
            print(f"    {exc} Tentando de novo ({attempt + 1}/{ATTEMPTS}).")
            lost = time.monotonic() - attempt_started
            runlog.account("retry (tempo perdido)", lost)
            runlog.event("retry", proxima=attempt + 1, de=ATTEMPTS, motivo=str(exc), espera_s=2,
                         tempo_perdido_s=round(lost, 1))
            screen.pause(1)
        except Exception as exc:
            runlog.error("tentativa:excecao", exc, n=attempt)
            raise


FIXES = {
    # Entry field: (button, what to type)
    "customer_name": ("Corrigir a SPE esperada", "Nome da SPE como aparece no Mega"),
    "issued_on": ("Corrigir a data de emissão", "Data de emissão (dd/mm/aaaa)"),
    "due": ("Corrigir o vencimento", "Vencimento (dd/mm/aaaa)"),
    "amount": ("Corrigir o valor", "Valor, como 8.500,00"),
    "number": ("Corrigir o número da nota", "Número da nota"),
}


def _parse_fix(field_name: str, text: str):
    text = text.strip()
    if not text:
        raise ValueError("vazio")
    if field_name in ("issued_on", "due"):
        return datetime.strptime(text, "%d/%m/%Y").date()
    if field_name == "amount":
        try:
            value = Decimal(text.replace("R$", "").strip().replace(".", "").replace(",", "."))
        except InvalidOperation as exc:
            raise ValueError("valor inválido") from exc
        if value <= 0:
            raise ValueError("valor inválido")
        return value
    if field_name == "number":
        if not text.isdigit():
            raise ValueError("número inválido")
        return text
    return text


def _decide(state: State, exc: Divergence) -> None:
    """Ask the operator what to do with a divergence. Returns to run the step again;
    raises to leave the measurement (exception) or the run (stop).

    Nothing here closes the session: the panel keeps working after any answer.
    """
    entry = state.entry
    writing = state.run_id is not None or bool(state.intended)
    prompt = (
        f"Medição {entry.medicao}: divergência em {exc.campo}. "
        f"Esperado: {exc.esperado or '-'}. Na tela: {exc.lido or '-'}. O que fazer?"
    )
    while True:
        options: list[tuple[str, str]] = []
        if exc.waivable:
            options.append(("seguir", "Seguir mesmo assim"))
        options.append(("reler", "Ler de novo"))
        fixes = ([exc.fix] if exc.fix in FIXES else []) + [f for f in FIXES if f != exc.fix]
        options += [(f"corrigir:{f}", FIXES[f][0]) for f in fixes]
        if not writing:  # something already written in Mega cannot be set aside
            options.append(("excecao", "Registrar exceção e ir para a próxima medição"))
        options.append(("parar", "Parar a execução"))
        answer = control.ask(prompt, tuple(options), alert=True, hint=True).strip().lower()
        runlog.event("divergencia:resposta", tipo=exc.kind, resposta=answer or "(vazio)")
        if not answer:
            control.raise_if_stopped()  # an empty answer is only a stop (panel) or a stray Enter (terminal)
            continue
        if answer == "parar":
            raise control.StopRequested("Parada pedida na divergência.")
        if answer == "excecao" and not writing:
            raise OperatorException(f"exceção registrada pelo operador: {exc}")
        if answer == "reler":
            return
        if answer == "seguir" and exc.waivable:
            entry.waived.add(exc.kind)
            entry.notes.append(f"seguiu mesmo assim ({exc.campo}: esperado {exc.esperado}, tela {exc.lido})")
            return
        if answer.startswith("corrigir:") and answer[9:] in FIXES:
            field_name = answer[9:]
            typed = control.ask(
                f"Digite o novo valor. {FIXES[field_name][1]}", (("", "Cancelar"),), text=FIXES[field_name][1],
            )
            if not typed.strip():
                control.raise_if_stopped()
                continue
            try:
                new = _parse_fix(field_name, typed)
            except (ValueError, InvalidOperation) as why:
                print(f"    Valor não aceito ({why}); escolha de novo.")
                continue
            old = getattr(entry, field_name)
            setattr(entry, field_name, new)
            entry.notes.append(f"corrigido pelo operador: {field_name} {old} -> {new}")
            runlog.event("divergencia:corrigido", campo=field_name, antes=str(old), depois=str(new))
            return


def _key(entry) -> str:
    return make_idempotency_key([entry.contrato, entry.medicao, entry.number, entry.provider_id])


def _intend(ledger: RunLedger, state: State, name: str) -> None:
    """Record, before the click, that Mega is about to be written."""
    if state.run_id is None:
        # The key is reserved only now, so that a failure before any write can be retried.
        try:
            state.run_id = ledger.create(
                RunMode.SUPERVISED, f"medicao_{state.entry.medicao}", _key(state.entry)
            )
        except DuplicateRunError as exc:
            raise BusinessException(
                "esta nota já tem um lançamento registrado neste computador"
            ) from exc
        for status in (RunStatus.ANALYZING, RunStatus.READY, RunStatus.EXECUTING):
            ledger.transition(state.run_id, status, status.value)
    ledger.record_stage(state.run_id, f"intencao_{name}")
    state.intended.add(name)


def build_entry(review: Review, remote_names: dict[str, str], spe_aliases=()) -> forms.Entry:
    """Turn an approved review into the values to type."""
    invoice = review.invoice
    names = [(review.arquivo_nf, "nf")]
    if review.arquivo_boleto and review.arquivo_boleto != review.arquivo_nf:
        names.append((review.arquivo_boleto, "bol"))
    files = []
    for local, description in names:
        if local not in remote_names:
            # A file inside a zip, for example, cannot be picked in the Abrir dialog.
            raise ScreenError(f"Não sei o nome no servidor do anexo '{local}'.")
        files.append((remote_names[local], description))
    if len({remote for remote, _ in files}) != len(files):
        raise ScreenError("Nota e boleto têm o mesmo nome em WebFile.")
    return forms.Entry(
        contrato=review.contrato,
        medicao=review.medicao,
        fornecedor=review.fornecedor,
        amount=invoice.amount,
        number=invoice.number,
        issued_on=invoice.issued_on,
        provider_id=invoice.provider_id,
        customer_name=forms.customer_in_mega(invoice.customer_name, spe_aliases),
        due=datetime.strptime(review.vencimento, "%d/%m/%Y").date(),
        line=review.linha_digitavel,
        bank=None if review.linha_digitavel else invoice.bank,
        banks=() if review.linha_digitavel else invoice.banks,
        files=files,
    )


class Report:
    """lancamentos.csv: one line per measurement that was looked at."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def __call__(self, contrato: str, medicao: str, nota: str, result: str, reason: str = "") -> None:
        print(f"    medição {medicao}: {result}{f' ({reason})' if reason else ''}")
        runlog.event("resultado", contrato=contrato, medicao=medicao, nota=nota, resultado=result, motivo=reason)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        try:
            with self.path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as target:
                writer = csv.writer(target, delimiter=";")
                if new:
                    writer.writerow(["quando", "contrato", "medicao", "nota", "resultado", "motivo"])
                writer.writerow(
                    [f"{datetime.now():%d/%m/%Y %H:%M}", contrato, medicao, nota, result, reason]
                )
        except OSError:
            runlog.warn("relatorio:erro_ao_gravar", arquivo=str(self.path))
            print("    (não consegui gravar lancamentos.csv; ele está aberto no Excel?)")


def files_needed(folder: Path, extra_holidays, *, rehearsal: bool) -> set[str] | None:
    """Files of an earlier download that Mega must receive again; None to export all.

    Only an approved measurement is reused, so a pending one is looked at afresh.
    """
    review = review_folder(folder, extra_holidays)
    if not review.resultado.startswith("apto_"):
        return None
    if rehearsal:  # nothing is attached
        return set()
    return {name for name in (review.arquivo_nf, review.arquivo_boleto) if name}


def _choose(
    screen, downloads, config: AppConfig, ledger: RunLedger, first, last, wanted, record,
    *, count: int | None, tried: set[str], report: Report, rehearsal: bool = False,
) -> list:
    """Look at `count` measurements in the Follow-Up and return those that may be launched."""
    chosen: list = []
    counted: set[str] = set()  # ready measurements; pending and already launched ones do not count
    skipped: list[tuple[str, str]] = []

    def accept(measurement, folder) -> bool:
        review = review_folder(folder, config.extra_holidays)
        reasons = list(review.motivos)
        entry = None
        if review.resultado.startswith("apto_"):
            try:
                entry = build_entry(review, measurement.remotos, config.spe_aliases)
            except ScreenError as exc:
                reasons.append(str(exc))
        launched = entry is not None and ledger.has_supervised_key(_key(entry))
        tried.add(measurement.medicao)
        if launched:
            # Done before: set it aside and go to the next one, without using up the limit.
            report(
                measurement.contrato, measurement.medicao, entry.number, "ja_lancada",
                "já há um lançamento desta nota registrado neste computador; pulei para a próxima",
            )
            return False
        if entry is None or reasons:
            # A pending measurement never uses up the limit: the run goes on to the next one
            # until `count` are ready or the list ends, and every skip is logged with its reason.
            number = review.invoice.number if review.invoice else ""
            why = "; ".join(reasons) or review.resultado
            report(measurement.contrato, measurement.medicao, number, "pendente", why)
            skipped.append((measurement.medicao, why))
            control.record_skipped(
                measurement.medicao, measurement.contrato, number, why,
                f"{first:%d/%m/%Y}", f"{last:%d/%m/%Y}",
            )
            return False
        counted.add(measurement.medicao)
        enough = count is not None and len(counted) >= count
        print(f"    apta: {review.resultado}")
        runlog.event("medicao:apta", medicao=measurement.medicao, resultado=review.resultado)
        entry.folder = folder
        chosen.append(entry)
        return enough

    flow.run_follow_up(
        screen, downloads, first, last, config.download_dir, step=record, accept=accept,
        only=wanted, skip=frozenset(tried),
        sufficient=lambda measurement, folder: review_folder(folder, config.extra_holidays)
        .resultado.startswith("apto_"),
        needed=lambda folder: files_needed(folder, config.extra_holidays, rehearsal=rehearsal),
    )
    if skipped:
        print(f"Medições deixadas como exceção nesta busca ({len(skipped)}):")
        for medicao, why in skipped:
            print(f"    {medicao}: {why}")
        runlog.event("busca:excecoes", total=len(skipped), medicoes=[m for m, _ in skipped])
    return chosen


def _finish(ledger: RunLedger, state: State, report: Report) -> None:
    entry = state.entry
    if entry.outcome == payment.HIERARCHY:
        ledger.transition(state.run_id, RunStatus.BLOCKED, "hierarquia")
        result = "nota_gravada_financeiro_barrado"
    else:
        ledger.transition(state.run_id, RunStatus.COMPLETED, entry.outcome)
        print("\aATENÇÃO: o financeiro foi gerado.")
        result = entry.outcome
    state.finished = True
    report(entry.contrato, entry.medicao, entry.number, result, "; ".join(getattr(entry, "notes", ())))


def process(
    screen, state: State, ledger: RunLedger, report: Report, *, until: str | None, record
) -> None:
    """Launch one entry; return when it is finished or set aside with a known reason."""
    entry = state.entry
    if not state.finished:
        print(f"Medição {entry.medicao}, nota {entry.number}, {entry.fornecedor}")
        try:
            run_steps(screen, state, steps(), ledger, until=until, record=record)
        except AccountMissing as exc:
            if state.run_id is None:
                raise
            ledger.transition(state.run_id, RunStatus.BLOCKED, "conta_nao_cadastrada")
            state.finished = True
            report(entry.contrato, entry.medicao, entry.number, "nota_gravada_sem_financeiro", str(exc))
        except BusinessException as exc:
            if state.run_id is not None:
                raise
            record("excecao")
            forms.close_windows(screen, discard=True)
            result = "excecao_operador" if isinstance(exc, OperatorException) else "pendente"
            report(entry.contrato, entry.medicao, entry.number, result, str(exc))
            return
        else:
            if until:
                invoices.cancel_note(screen)
                record("ensaio_cancelado")
                print("Ensaio concluído; nada foi gravado.")
                return
            _finish(ledger, state, report)
    forms.close_windows(screen, discard=False)


@dataclass
class Plan:
    """What one `lancar` run needs besides the screen: period, logs, ledger and report."""

    first: date
    last: date
    limit: int | None
    wanted: str | None
    until: str | None
    session_folder: Path
    ledger: RunLedger
    report: Report


def begin(
    config: AppConfig, start: str | None, end: str | None, limit: int | None, wanted: str | None,
    until: str | None,
) -> Plan:
    """`limit` is how many measurements to look at, fit or not; None means all of them."""
    if limit is not None and limit < 1:
        raise ConfigurationError("--limite precisa ser positivo.")
    if until and limit != 1:
        raise ConfigurationError("O ensaio (--ate) usa uma única medição.")
    first, last = _period(start, end)
    control.forget_skipped(wanted)  # a retry of one measurement keeps the others listed
    session_folder = config.data_dir / "lancar" / f"{datetime.now():%Y%m%d-%H%M%S}"
    runlog.start(session_folder)
    runlog.event("execucao:inicio", comando="lancar", inicio=str(first), fim=str(last), limite=limit,
                 medicao=wanted, ate=until, pasta=str(session_folder))
    plan = Plan(
        first=first, last=last, limit=limit, wanted=wanted, until=until,
        session_folder=session_folder, ledger=RunLedger(config.database_path),
        report=Report(config.download_dir / f"{first:%Y-%m-%d}_a_{last:%Y-%m-%d}" / "lancamentos.csv"),
    )
    if until:
        print("Ensaio: para antes do primeiro Confirmar e não grava nada.")
    else:
        amount = "TODAS as medições" if limit is None else f"{limit} medição(ões)"
        print(f"Lançamento REAL de {amount}: notas e anexos ficam gravados no Mega.")
    return plan


def run_command(
    config: AppConfig, start: str | None, end: str | None, limit: int | None, wanted: str | None,
    until: str | None,
) -> int:
    plan = begin(config, start, end, limit, wanted, until)
    credentials = load_credentials(config.env_file)
    with BrowserSession(
        user_data_dir=orion_profile_directory(), maximized=True, timeout_ms=60_000
    ) as session:
        downloads = DownloadCollector(session)
        try:
            runlog.set_context(etapa="login")
            screen = portal_login(session, config.orion_url, credentials.portal)
            launch_mega(screen)
            mega_login(screen, credentials.app)
            screen.wait_stable()
            runlog.set_context(etapa=None)
        except Exception as exc:
            runlog.error("login:falhou", exc)
            runlog.finish()
            print(f"\aParei no login: {safe_browser_error_detail(exc)}")
            _wait_enter(
                "Confira a janela do navegador e pressione Enter para fechar. ",
                (("", "Fechar"),), alert=True,
            )
            return 2
        code, _ = execute(config, screen, downloads, plan)
        return code


def _gate(where: str) -> str:
    """Between measurements: if the panel asked for a pause, wait here for the operator."""
    if not control.pause_requested():
        return ""
    control.clear_pause()
    runlog.event("pausa:inicio", onde=where)
    answer = control.ask(
        "Pausado pelo painel. O que fazer agora?",
        (("", "Continuar"), ("pular", "Pular a próxima medição"), ("parar", "Parar a execução")),
    )
    if answer == "parar":
        raise control.StopRequested("Parada pedida na pausa.")
    return answer


def _set_aside(screen, state: State, report: Report, why: str) -> None:
    """Leave the entry for later. Only valid before anything was written in Mega."""
    entry = state.entry
    forms.close_windows(screen, discard=True)
    state.finished = True
    report(entry.contrato, entry.medicao, entry.number, "pendente", why)
    runlog.event("medicao:pulada", medicao=entry.medicao, motivo=why)


def execute(
    config: AppConfig, screen, downloads: DownloadCollector, plan: Plan, *, worker: bool = False,
) -> tuple[int, object]:
    """Launch the queue on a logged-in screen; a stop asks to resume in the same session.

    In `worker` mode a clean run returns at once, and leaving after a failure keeps the
    browser logged in for the next command. Returns the exit code and the screen.
    """
    first, last, limit, wanted, until = plan.first, plan.last, plan.limit, plan.wanted, plan.until
    session_folder, ledger, report = plan.session_folder, plan.ledger, plan.report
    leave = "Voltar ao painel (mantém o login)" if worker else "Fechar"
    queue: list = []
    tried: set[str] = set()
    state: State | None = None
    written = 0
    exhausted = False
    while True:
        run_folder = config.data_dir / "lancar" / f"{datetime.now():%Y%m%d-%H%M%S}"
        record = _Recorder(run_folder, screen)
        runlog.event("rodada:inicio", capturas=str(run_folder))
        screen.actions = ActionLog(run_folder / "acoes.jsonl")
        screen.shots_dir = session_folder / "acoes"  # one screenshot per action, same folder across resumes
        failed = None
        try:
            while True:
                if state is None:
                    if not queue:
                        # With a limit, a measurement that fails before writing does not count:
                        # look for another one until `limit` are written or the list ends.
                        missing = None if limit is None else limit - written
                        if exhausted and (until or missing is None or missing <= 0):
                            break
                        queue = _choose(
                            screen, downloads, config, ledger, first, last, wanted, record,
                            count=missing if exhausted else limit, tried=tried, report=report,
                            rehearsal=bool(until),
                        )
                        exhausted = True
                        if not queue:
                            break
                    state = State(entry=queue.pop(0))
                    if worker and _gate("medicao") == "pular":
                        _set_aside(screen, state, report, "pulada pelo operador na pausa")
                        state = None
                        continue
                process(screen, state, ledger, report, until=until, record=record)
                written += state.run_id is not None
                state = None
                if until:
                    break
        except Exception as exc:
            failed = exc
            runlog.error("parou", exc)
            screen.save_failure("parou")
            print(f"\aParei: {safe_browser_error_detail(exc)}")
            record("erro")
        print(f"Capturas em {run_folder}")
        print(screen.actions.summary())
        print(runlog.summary())
        print(f"Log completo em {session_folder / 'run.log'}")
        runlog.finish()
        print(f"Relatório em {report.path}")
        if failed is None:
            print(f"Fim: {written} nota(s) gravada(s) nesta execução.")
            if not worker:
                again = _wait_enter(
                    "Fim da execução. Confira a tela. Quer ler de novo as medições deixadas como exceção?",
                    (("", "Fechar"), ("novamente", "Ler de novo as pendentes")),
                ).strip().lower()
                if again == "novamente" and not until:
                    tried.clear()
                    queue, exhausted, written = [], False, 0
                    runlog.start(session_folder)
                    runlog.event("operador:resposta", resposta="ler_de_novo")
                    continue
            return 0, screen
        writing = state is not None and state.run_id is not None and not state.finished
        if writing:
            print("Já houve gravação no Mega nesta nota. r retoma sem repetir o que gravou.")
        untouched = state is not None and not state.intended and state.run_id is None
        if worker:
            where = getattr(screen, "stage", None) or "escolha das medições"
            prompt = f"Parou na etapa «{where}»: {safe_browser_error_detail(failed)}"
            options = [("r", "Retomar daqui (não repete o que já gravou)")]
            if untouched:  # nothing written yet: going back or skipping loses nothing
                options += [
                    ("voltar", "Voltar ao início desta medição"),
                    ("pular", "Pular esta medição"),
                ]
            options.append(("", leave))
            answer = _wait_enter(prompt, tuple(options), alert=True).strip().lower()
        else:
            answer = _wait_enter(
                f"[r] retomar sem novo login, [Enter] {leave.lower()}: ",
                (("r", "Retomar sem novo login"), ("", leave)), alert=True,
            ).strip().lower()
        runlog.event("operador:resposta", resposta=answer or "fechar")
        if answer in ("voltar", "pular") and untouched:
            try:
                if answer == "voltar":
                    forms.close_windows(screen, discard=True)
                    state.done.clear()
                    runlog.event("medicao:voltou_ao_inicio", medicao=state.entry.medicao)
                else:
                    _set_aside(screen, state, report, "pulada pelo operador após erro")
                    state = None
            except Exception as exc:
                runlog.error("voltar:falhou", exc)
                print(f"Não consegui limpar a tela: {safe_browser_error_detail(exc)}")
            answer = "r"
        if answer != "r":
            if writing:
                ledger.transition(
                    state.run_id, RunStatus.UNCERTAIN, "parado", ErrorCategory.INTERFACE
                )
                print("Registrado como incerto: confira a nota no Mega; o robô não vai repetir.")
                entry = state.entry
                report(entry.contrato, entry.medicao, entry.number, "incerto", str(failed))
            return 2, screen
        try:
            for module in (
                winocr, vision, screen_module, save_dialog, flow, forms, measurements, invoices,
                payment,
            ):
                importlib.reload(module)
            screen = screen_module.RemoteScreen(screen.page)
            runlog.start(session_folder)  # same folder: marks the resume
        except Exception as exc:
            runlog.error("recarga:falhou", exc)
            print(f"Não consegui recarregar o código: {safe_browser_error_detail(exc)}")


def _wait_enter(prompt: str, options: tuple[tuple[str, str], ...] = (("", "Fechar"),), *, alert: bool = False) -> str:
    return control.ask(prompt, options, alert=alert)
