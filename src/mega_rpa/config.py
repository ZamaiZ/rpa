"""Strict local configuration with safe defaults."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Any

from .errors import ConfigurationError


_SECRET_PARTS = (
    "password",
    "passwd",
    "token",
    "cookie",
    "secret",
    "credential",
    "authorization",
    "session",
)
_TOP_KEYS = {"environment", "paths", "ocr", "execution", "orion"}
_DEFAULT_ORION_URL = "https://orion.seniorcloud.com.br/"


@dataclass(frozen=True, slots=True)
class AppConfig:
    config_path: Path | None
    environment: str
    data_dir: Path
    database_path: Path
    input_root: Path
    tesseract_exe: Path | None
    tessdata: Path | None
    ocr_language: str
    writes_enabled: bool
    flow_approved: bool
    non_production_confirmed: bool
    idempotency_fields: tuple[str, ...]
    required_fields: tuple[str, ...]
    orion_url: str
    download_dir: Path
    env_file: Path
    extra_holidays: tuple[date, ...] = ()
    # (name on the invoice, name in the Mega window title): legal name of the customer vs its SPE
    spe_aliases: tuple[tuple[str, str], ...] = ()

    @property
    def supervised_ready(self) -> bool:
        return (
            self.writes_enabled
            and self.flow_approved
            and self.non_production_confirmed
            and self.environment in {"development", "non-production"}
            and bool(self.idempotency_fields)
        )


def _fail_unknown_keys(value: dict[str, Any], allowed: set[str], context: str) -> None:
    unknown = set(value) - allowed
    if unknown:
        names = ", ".join(sorted(unknown))
        raise ConfigurationError(f"Chaves não reconhecidas em {context}: {names}.")


def _reject_secret_keys(value: Any, context: str = "configuração") -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = re.sub(r"[^a-z]", "", str(key).lower())
            if any(part in normalized for part in _SECRET_PARTS):
                raise ConfigurationError(
                    f"A chave {context}.{key} parece conter credencial/sessão e não é permitida."
                )
            _reject_secret_keys(nested, f"{context}.{key}")
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            _reject_secret_keys(nested, f"{context}[{index}]")


def _string(value: Any, name: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ConfigurationError(f"{name} deve ser texto" + ("." if not allow_empty else " (pode ser vazio)."))
    return value


def _boolean(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise ConfigurationError(f"{name} deve ser booleano.")
    return value


def _path_value(value: Any, name: str, base: Path) -> Path:
    raw = _string(value, name)
    if PureWindowsPath(raw).drive.startswith("\\\\"):
        raise ConfigurationError(f"{name} não pode apontar para um compartilhamento UNC.")
    path = Path(raw).expanduser()
    return (base / path).resolve() if not path.is_absolute() else path.resolve()


def _string_list(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ConfigurationError(f"{name} deve ser uma lista de textos não vazios.")
    if len(set(value)) != len(value):
        raise ConfigurationError(f"{name} não pode conter valores repetidos.")
    return tuple(value)


def load_config(path: Path | None = None) -> AppConfig:
    """Read the local JSON config, or return fail-closed defaults when absent."""
    explicit_path = path is not None
    config_path = path.expanduser() if explicit_path else Path("config.local.json")
    if PureWindowsPath(str(config_path)).drive.startswith("\\\\"):
        raise ConfigurationError("O arquivo de configuração não pode estar em um compartilhamento UNC.")
    config_path = config_path.resolve() if explicit_path or config_path.exists() else None
    if explicit_path and (config_path is None or not config_path.is_file()):
        raise ConfigurationError("O arquivo de configuração informado não existe ou não é um arquivo.")
    if config_path is not None and config_path.exists() and not config_path.is_file():
        raise ConfigurationError("O caminho de configuração não aponta para um arquivo.")
    if config_path is not None and config_path.is_file():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigurationError(f"Não foi possível ler a configuração: {exc.__class__.__name__}.") from exc
        if not isinstance(raw, dict):
            raise ConfigurationError("A configuração deve ser um objeto JSON.")
        _reject_secret_keys(raw)
        _fail_unknown_keys(raw, _TOP_KEYS, "raiz")
        base = config_path.parent
    else:
        raw = {}
        base = Path.cwd().resolve()

    paths = raw.get("paths", {})
    ocr = raw.get("ocr", {})
    execution = raw.get("execution", {})
    orion = raw.get("orion", {})
    for name, value, allowed in (
        # Accept the unused logs_dir field from the first generated example so
        # setup can preserve a local config across this schema refinement.
        ("paths", paths, {"data_dir", "database", "logs_dir", "input_root"}),
        ("ocr", ocr, {"tesseract_exe", "tessdata", "language"}),
        ("orion", orion, {"url", "download_dir", "holidays", "spe_aliases"}),
        (
            "execution",
            execution,
            {"writes_enabled", "flow_approved", "non_production_confirmed", "idempotency_fields", "required_fields"},
        ),
    ):
        if not isinstance(value, dict):
            raise ConfigurationError(f"{name} deve ser um objeto JSON.")
        _fail_unknown_keys(value, allowed, name)

    environment = raw.get("environment", "development")
    if environment not in {"development", "non-production", "production"}:
        raise ConfigurationError("environment deve ser development, non-production ou production.")

    data_dir = _path_value(paths.get("data_dir", ".local"), "paths.data_dir", base)
    database_path = _path_value(
        paths.get("database", ".local/mega_rpa.sqlite3"), "paths.database", base
    )
    if "logs_dir" in paths:
        _path_value(paths["logs_dir"], "paths.logs_dir", base)
    input_root = _path_value(paths.get("input_root", "examples"), "paths.input_root", base)

    tesseract_raw = ocr.get("tesseract_exe")
    tessdata_raw = ocr.get("tessdata")
    if tesseract_raw is not None and not isinstance(tesseract_raw, str):
        raise ConfigurationError("ocr.tesseract_exe deve ser texto ou null.")
    if tessdata_raw is not None and not isinstance(tessdata_raw, str):
        raise ConfigurationError("ocr.tessdata deve ser texto ou null.")
    tesseract_exe = _path_value(tesseract_raw, "ocr.tesseract_exe", base) if tesseract_raw else None
    tessdata = _path_value(tessdata_raw, "ocr.tessdata", base) if tessdata_raw else None
    ocr_language = _string(ocr.get("language", "por"), "ocr.language")

    orion_url = _string(orion.get("url", _DEFAULT_ORION_URL), "orion.url")
    if not orion_url.startswith("https://"):
        raise ConfigurationError("orion.url deve começar com https://.")
    download_dir = _path_value(
        orion.get("download_dir", "~/Downloads/Markinvest-Mega"), "orion.download_dir", base
    )

    try:
        extra_holidays = tuple(
            date.fromisoformat(item) for item in _string_list(orion.get("holidays", []), "orion.holidays")
        )
    except ValueError as exc:
        raise ConfigurationError("orion.holidays deve ter datas no formato AAAA-MM-DD.") from exc

    aliases = orion.get("spe_aliases", {})
    if not isinstance(aliases, dict) or any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
        for k, v in aliases.items()
    ):
        raise ConfigurationError("orion.spe_aliases deve ser um objeto texto -> texto não vazios.")

    return AppConfig(
        spe_aliases=tuple(aliases.items()),
        extra_holidays=extra_holidays,
        orion_url=orion_url,
        download_dir=download_dir,
        env_file=base / ".env",
        config_path=config_path if config_path is not None and config_path.is_file() else None,
        environment=environment,
        data_dir=data_dir,
        database_path=database_path,
        input_root=input_root,
        tesseract_exe=tesseract_exe,
        tessdata=tessdata,
        ocr_language=ocr_language,
        writes_enabled=_boolean(execution.get("writes_enabled", False), "execution.writes_enabled"),
        flow_approved=_boolean(execution.get("flow_approved", False), "execution.flow_approved"),
        non_production_confirmed=_boolean(
            execution.get("non_production_confirmed", False), "execution.non_production_confirmed"
        ),
        idempotency_fields=_string_list(execution.get("idempotency_fields", []), "execution.idempotency_fields"),
        required_fields=_string_list(execution.get("required_fields", []), "execution.required_fields"),
    )
