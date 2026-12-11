"""Command line entry points for diagnosis, local simulation and status."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Sequence

from ..adapters.mega.simulated import SimulationScenario
from ..config import AppConfig, load_config
from ..credentials import missing_credentials
from ..documents.pdf import extract_pdf
from ..domain.models import RunMode
from ..errors import ConfigurationError, DocumentError, MegaRpaError
from ..intake.json_fixture import JsonFixtureIntake
from ..observability.logging import configure_logging
from ..persistence.instance_lock import InstanceLock
from ..persistence.ledger import RunLedger
from .service import Application


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mega-rpa", description="Robô de lançamento de AP no Mega.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--log-level", default="INFO", choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("doctor", help="Diagnostica configuração e dependências locais.")

    run = commands.add_parser("run", help="Analisa uma entrada local sem abrir o Mega.")
    run.add_argument("--mode", required=True, choices=(RunMode.DRY_RUN.value, RunMode.SUPERVISED.value))
    run.add_argument("--input", required=True, type=Path)

    simulate = commands.add_parser("simulate", help="Executa cenário exclusivamente fictício.")
    simulate.add_argument("--scenario", required=True, choices=tuple(item.value for item in SimulationScenario))

    commands.add_parser("orion-probe", help="Prova técnica acompanhada no Orion, sem gravar no Mega.")

    follow = commands.add_parser("follow-up", help="Baixa os anexos das medições liberadas e confere, sem gravar.")
    follow.add_argument("--inicio", help="DD/MM/AAAA (padrão: segunda da semana que vem)")
    follow.add_argument("--fim", help="DD/MM/AAAA (padrão: domingo da semana que vem)")
    follow.add_argument("--limite", type=int, help="Máximo de medições exportadas nesta execução")

    launch = commands.add_parser("lancar", help="Lança APs de medições no Mega (grava de verdade).")
    amount = launch.add_mutually_exclusive_group()
    amount.add_argument("--limite", type=int, default=1, help="Quantas medições processar (padrão: 1)")
    amount.add_argument("--todas", action="store_true", help="Todas as medições aptas do período")
    launch.add_argument("--medicao", help="Número da medição (padrão: a primeira apta)")
    launch.add_argument("--ate", choices=("itens",), help="Ensaio: para antes de gravar e cancela")
    launch.add_argument("--inicio", help="DD/MM/AAAA (padrão: segunda da semana que vem)")
    launch.add_argument("--fim", help="DD/MM/AAAA (padrão: domingo da semana que vem)")

    analyze = commands.add_parser("analisar", help="Confere anexos já baixados, sem abrir o Mega.")
    analyze.add_argument("pasta", nargs="?", type=Path, help="Pasta do período (padrão: a mais recente)")

    commands.add_parser(
        "worker", help="Sessão persistente: entra uma vez e recebe comandos do painel."
    )

    panel = commands.add_parser("ui", help="Abre o painel web local (localhost).")
    panel.add_argument("--port", type=int, default=8765)
    panel.add_argument("--no-open", action="store_true", help="Não abre o navegador sozinho")
    panel.add_argument(
        "--host", default=None, help="Endereço de escuta (padrão 127.0.0.1 ou MEGA_RPA_HOST; em Docker, 0.0.0.0)"
    )

    status = commands.add_parser("status", help="Lista metadados das execuções locais.")
    status.add_argument("--limit", type=int, default=50)
    return parser


def _ocr_status(config: AppConfig) -> dict[str, object]:
    return {
        "available": False,
        "supported": False,
        "engine_configured": config.tesseract_exe is not None and config.tessdata is not None,
        "language": config.ocr_language,
        "reason": "o adaptador OCR ainda não foi implementado; configurar Tesseract não habilita PDFs escaneados",
    }


def _windows_ocr_status() -> dict[str, object]:
    """Optional: without it the screen is still read, only many times slower."""
    try:
        from ..adapters.mega import winocr
    except ImportError:
        return {"available": False}
    if winocr.available():
        return {"available": True, "language": winocr.LANGUAGE}
    if sys.platform != "win32":
        return {"available": False, "reason": "o OCR do Windows só existe no Windows; o robô usa o RapidOCR"}
    return {
        "available": False,
        "reason": f"faltam os pacotes winrt ou o OCR do Windows em {winocr.LANGUAGE}; "
        "o robô usa o leitor lento",
    }


def _browser_status() -> dict[str, object]:
    if importlib.util.find_spec("playwright") is None:
        return {"playwright_installed": False, "chromium_installed": False}
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            chromium_installed = Path(playwright.chromium.executable_path).is_file()
    except Exception as exc:
        return {
            "playwright_installed": True,
            "chromium_installed": False,
            "reason": f"não foi possível localizar o Chromium ({exc.__class__.__name__})",
        }
    return {"playwright_installed": True, "chromium_installed": chromium_installed}


def _doctor(config: AppConfig) -> tuple[dict[str, object], int]:
    python_supported = (3, 11) <= sys.version_info[:2] < (3, 15)
    pymupdf_installed = importlib.util.find_spec("pymupdf") is not None
    browser = _browser_status()
    ocr = _ocr_status(config)
    report = {
        "ok": python_supported and pymupdf_installed and all(
            importlib.util.find_spec(name) is not None for name in ("cv2", "rapidocr_onnxruntime")
        ) and browser["playwright_installed"] and browser["chromium_installed"],
        "python": {"version": ".".join(map(str, sys.version_info[:3])), "supported": python_supported},
        "pymupdf": {"installed": pymupdf_installed},
        "browser": browser,
        "ocr": ocr,
        "vision": {
            **{name: importlib.util.find_spec(name) is not None for name in ("cv2", "rapidocr_onnxruntime")},
            "windows_ocr": _windows_ocr_status(),
        },
        "orion": {"url": config.orion_url, "missing_credentials": missing_credentials(config.env_file)},
        "configuration": {
            "path": str(config.config_path) if config.config_path else None,
            "loaded": config.config_path is not None,
            "database_path": str(config.database_path),
            "writes_enabled": config.writes_enabled,
        },
        "gates": {
            "gate_0_flow_approved": config.flow_approved,
            "gate_1_orion_proven": False,
            "real_mega_adapter_available": False,
            "supervised_ready": False,
        },
    }
    return report, 0 if report["ok"] else 1


def _load_item(config: AppConfig, input_path: Path):
    return JsonFixtureIntake(config.input_root).load(input_path)


def _document_summary(item) -> tuple[list[str], list[dict[str, object]], list[tuple[str, int]]]:
    issues: list[str] = []
    summary: list[dict[str, object]] = []
    references: list[tuple[str, int]] = []
    for path in item.document_paths:
        try:
            document = extract_pdf(path)
        except DocumentError as exc:
            issues.append(f"Documento não processado ({exc.__class__.__name__}).")
            summary.append({"file_name": path.name, "error_category": "documento"})
            continue
        if document.needs_ocr:
            pages = ",".join(str(number) for number in document.needs_ocr)
            issues.append(f"OCR não implementado para {path.name}, página(s) {pages}.")
        if document.sufficiency_unknown:
            pages = ",".join(str(number) for number in document.sufficiency_unknown)
            issues.append(
                f"Suficiência do texto não validada para {path.name}, página(s) {pages}; Gate 0 precisa definir os campos."
            )
        references.append((document.sha256, len(document.pages)))
        summary.append(
            {
                "file_name": document.file_name,
                "page_count": len(document.pages),
                "native_text_pages": sum(page.method == "text" for page in document.pages),
                "ocr_pages": sum(page.method == "ocr" for page in document.pages),
                "needs_ocr_pages": list(document.needs_ocr),
                "sufficiency_unknown_pages": list(document.sufficiency_unknown),
            }
        )
    return issues, summary, references


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "ui":
        from ..ui.server import serve

        from ..browser.session import in_container

        return serve(args.port, not args.no_open and not in_container(), args.config, args.host)
    try:
        config = load_config(args.config)
        configure_logging(args.log_level)
        if args.command == "doctor":
            report, exit_code = _doctor(config)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return exit_code

        if args.command == "orion-probe":
            from .orion_probe import run_probe

            with InstanceLock(config.data_dir / "instance.lock"):
                run_probe(config)
            return 0

        if args.command == "worker":
            from .worker import run_worker

            with InstanceLock(config.data_dir / "instance.lock"):
                return run_worker(config)

        if args.command == "follow-up":
            from .follow_up import run_command

            with InstanceLock(config.data_dir / "instance.lock"):
                return run_command(config, args.inicio, args.fim, args.limite)

        if args.command == "lancar":
            from .launch import run_command as run_launch

            with InstanceLock(config.data_dir / "instance.lock"):
                limit = None if args.todas else args.limite
                return run_launch(config, args.inicio, args.fim, limit, args.medicao, args.ate)

        if args.command == "analisar":
            from .analyze import run_analysis

            return run_analysis(config, args.pasta)

        if args.command == "status":
            if args.limit < 1 or args.limit > 500:
                raise ConfigurationError("--limit precisa estar entre 1 e 500.")
            if not config.database_path.is_file():
                print(json.dumps({"runs": []}, ensure_ascii=False, indent=2))
                return 0
            runs = RunLedger(config.database_path).list_recent_readonly(args.limit)
            print(
                json.dumps(
                    {
                        "runs": [
                            {
                                "run_id": run.run_id,
                                "mode": run.mode.value,
                                "item_id": run.item_id,
                                "status": run.status.value,
                                "created_at": run.created_at,
                                "last_confirmed_stage": run.last_confirmed_stage,
                                "error_category": run.error_category.value if run.error_category else None,
                                "operator_action": (
                                    "Conferir manualmente no Mega antes de qualquer retomada; não repetir."
                                    if run.status.value == "incerto" and run.mode is RunMode.SUPERVISED
                                    else "Resultado somente simulado; nenhum Mega foi acionado. Não repetir como operação real."
                                    if run.status.value == "incerto" and run.mode is RunMode.SIMULATED
                                    else None
                                ),
                            }
                            for run in runs
                        ]
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        ledger = RunLedger(config.database_path)
        application = Application(config, ledger)
        with InstanceLock(config.data_dir / "instance.lock"):
            if args.command == "simulate":
                result = application.simulate(SimulationScenario(args.scenario))
                print(json.dumps(_result_dict(result), ensure_ascii=False, indent=2, default=str))
                return 0

            item = _load_item(config, args.input)
            if args.mode == RunMode.SUPERVISED.value:
                result = application.supervised(item)
                print(json.dumps(_result_dict(result), ensure_ascii=False, indent=2, default=str))
                return 3

            issues, documents, references = _document_summary(item)
            result = application.dry_run(item, document_issues=issues, document_refs=references)
            payload = _result_dict(result)
            payload["details"]["documents"] = documents
            print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
            return 0 if result.status.value == "pronto" else 2
    except (ConfigurationError, MegaRpaError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            json.dumps({"ok": False, "error": f"Falha operacional ({exc.__class__.__name__})."}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    parser.error("comando não reconhecido")
    return 2


def _result_dict(result) -> dict[str, object]:
    return {
        "run_id": result.run_id,
        "mode": result.mode.value,
        "status": result.status.value,
        "item_id": result.item_id,
        "message": result.message,
        "last_confirmed_stage": result.last_confirmed_stage,
        "error_category": result.error_category.value if result.error_category else None,
        "details": dict(result.details),
    }
