"""Reading and writing config.local.json with the robot's own validation, plus doctor/status."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..config import AppConfig, load_config
from ..credentials import missing_credentials
from ..errors import ConfigurationError

CONFIG_NAME = "config.local.json"
EXAMPLE_NAME = "config.example.json"
EDITABLE_TOP = {"environment", "paths", "ocr", "execution", "orion"}


def config_path(root: Path) -> Path:
    return root / CONFIG_NAME


def read_raw(root: Path) -> dict:
    """The saved config, or the example one when none was saved yet."""
    for name in (CONFIG_NAME, EXAMPLE_NAME):
        path = root / name
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ConfigurationError(f"Não foi possível ler {name}: {exc.__class__.__name__}.") from exc
            if isinstance(data, dict):
                return data
    return {}


def view(root: Path) -> dict:
    raw = read_raw(root)
    config = load_config(config_path(root) if config_path(root).is_file() else None)
    return {
        "arquivo": str(config_path(root)),
        "salvo": config_path(root).is_file(),
        "config": raw,
        "efetiva": _effective(config),
        "credenciais_faltando": missing_credentials(config.env_file),
    }


def _effective(config: AppConfig) -> dict:
    return {
        "environment": config.environment,
        "data_dir": str(config.data_dir),
        "download_dir": str(config.download_dir),
        "orion_url": config.orion_url,
        "feriados": [item.isoformat() for item in config.extra_holidays],
        "apelidos_spe": dict(config.spe_aliases),
    }


def validate_and_save(root: Path, new_config: dict) -> dict:
    """Validate with `load_config` on a sibling temp file, then replace the real file atomically."""
    if not isinstance(new_config, dict):
        raise ConfigurationError("A configuração deve ser um objeto JSON.")
    extra = set(new_config) - EDITABLE_TOP
    if extra:
        raise ConfigurationError(f"Chaves não reconhecidas na raiz: {', '.join(sorted(extra))}.")
    target = config_path(root)
    temporary = root / ".config.validar.json"
    try:
        temporary.write_text(json.dumps(new_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        load_config(temporary)
        if target.is_file():
            shutil.copyfile(target, target.with_suffix(".json.bak"))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return view(root)


def run_cli_json(root: Path, args: list[str], timeout: int = 90) -> tuple[int, dict | None, str]:
    """Run a read-only CLI command and parse its JSON output."""
    env = dict(os.environ, PYTHONUTF8="1")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(root / "src"), os.environ.get("PYTHONPATH", "")]))
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(root / ".local" / "ms-playwright"))
    process = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "mega_rpa", *args],
        cwd=root, env=env, capture_output=True, timeout=timeout, check=False,
    )
    out = process.stdout.decode("utf-8", errors="replace")
    err = process.stderr.decode("utf-8", errors="replace").strip()
    try:
        return process.returncode, json.loads(out), err
    except json.JSONDecodeError:
        return process.returncode, None, err or out.strip()
