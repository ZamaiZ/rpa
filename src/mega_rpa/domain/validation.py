"""Generic, explicitly configured validation helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .models import FieldValue, ValidationIssue


def validate_required(
    fields: Mapping[str, FieldValue], required_fields: Sequence[str]
) -> list[ValidationIssue]:
    """Report only missing or blank configured fields; infer no business rules."""
    issues: list[ValidationIssue] = []
    for name in required_fields:
        field_value = fields.get(name)
        if field_value is None or field_value.value is None:
            issues.append(ValidationIssue("required_missing", name, "Campo obrigatório ausente."))
            continue
        if isinstance(field_value.value, str) and not field_value.value.strip():
            issues.append(ValidationIssue("required_blank", name, "Campo obrigatório vazio."))
    return issues
