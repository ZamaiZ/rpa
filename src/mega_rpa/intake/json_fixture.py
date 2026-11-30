"""A strict local JSON intake for dry-run and fictitious examples only."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path, PureWindowsPath

from ..domain.models import FieldValue, SourceRef, WorkItem
from ..errors import ConfigurationError


_ALLOWED_KEYS = {"item_id", "fields", "documents"}


class JsonFixtureIntake:
    def __init__(self, allowed_root: Path) -> None:
        self.allowed_root = allowed_root.expanduser().resolve()

    def load(self, input_path: Path) -> WorkItem:
        windows_input_path = PureWindowsPath(str(input_path))
        if windows_input_path.drive.startswith("\\\\"):
            raise ConfigurationError("O arquivo de entrada não pode estar em um compartilhamento UNC.")
        if input_path.is_absolute() or windows_input_path.is_absolute() or windows_input_path.drive:
            raise ConfigurationError("Informe o arquivo de entrada por um caminho relativo local.")
        path = input_path.expanduser().resolve()
        self._require_within(path, self.allowed_root, "arquivo de entrada")
        if not path.is_file():
            raise ConfigurationError("O arquivo de entrada não existe ou não é um arquivo.")
        if path.stat().st_size > 1_000_000:
            raise ConfigurationError("O arquivo de entrada excede o limite de 1 MB.")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigurationError(f"Entrada JSON inválida ({exc.__class__.__name__}).") from exc
        if not isinstance(payload, dict):
            raise ConfigurationError("A entrada precisa ser um objeto JSON.")
        unknown = set(payload) - _ALLOWED_KEYS
        if unknown:
            raise ConfigurationError("A entrada contém chaves não reconhecidas.")

        item_id = payload.get("item_id")
        if not isinstance(item_id, str) or not item_id.strip():
            raise ConfigurationError("item_id precisa ser texto não vazio.")
        raw_fields = payload.get("fields", {})
        if not isinstance(raw_fields, dict):
            raise ConfigurationError("fields precisa ser um objeto JSON.")
        fields: dict[str, FieldValue] = {}
        for name, value in raw_fields.items():
            if not isinstance(name, str) or not name.strip():
                raise ConfigurationError("Os nomes dos campos devem ser textos não vazios.")
            if value is not None and not (isinstance(value, (str, Decimal)) or type(value) is int):
                raise ConfigurationError(f"O valor do campo {name} tem tipo não suportado.")
            fields[name] = FieldValue(
                name,
                value,
                raw_value=None if value is None else str(value),
                source=SourceRef(file_name=path.name, method="json"),
            )

        raw_documents = payload.get("documents", [])
        if not isinstance(raw_documents, list) or any(not isinstance(item, str) for item in raw_documents):
            raise ConfigurationError("documents precisa ser uma lista de caminhos relativos.")
        documents: list[Path] = []
        for relative_path in raw_documents:
            document_path = Path(relative_path)
            windows_document_path = PureWindowsPath(relative_path)
            if document_path.is_absolute() or windows_document_path.is_absolute() or windows_document_path.drive:
                raise ConfigurationError("Caminhos de documento absolutos não são aceitos nesta entrada local.")
            resolved = (path.parent / document_path).resolve()
            self._require_within(resolved, self.allowed_root, "documento")
            if not resolved.is_file():
                raise ConfigurationError("Um dos documentos informados não existe.")
            documents.append(resolved)

        return WorkItem(item_id=item_id.strip(), fields=fields, document_paths=tuple(documents))

    @staticmethod
    def _require_within(path: Path, root: Path, label: str) -> None:
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ConfigurationError(f"O {label} precisa ficar dentro da pasta de entrada autorizada.") from exc
