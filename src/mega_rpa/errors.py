"""Typed failures shared by the local automation foundation."""

from __future__ import annotations


class MegaRpaError(Exception):
    """Base class for expected operational errors."""

    category = "unknown"


class ConfigurationError(MegaRpaError):
    category = "configuration"


class DocumentError(MegaRpaError):
    category = "document"


class InvalidTransition(MegaRpaError):
    category = "state"


class DuplicateRunError(MegaRpaError):
    category = "duplicate"


class LockBusyError(MegaRpaError):
    category = "lock"


class BrowserAutomationError(MegaRpaError):
    category = "browser"


class ScreenError(MegaRpaError):
    """The remote screen is not in the expected state; stop instead of guessing."""

    category = "interface"


class BusinessException(ScreenError):
    """A known reason not to launch this item; record it and go on to the next."""

    category = "business"


class OperatorException(BusinessException):
    """The operator chose to set this item aside after a divergence."""


class Divergence(ScreenError):
    """What the screen shows differs from what the invoice says.

    It is a doubt, not yet an exception: the operator may continue anyway, read again,
    correct the data or set the item aside. `kind` names the check (for `Entry.waived`).
    """

    category = "business"

    def __init__(
        self, kind: str, message: str, *, campo: str = "", esperado: str = "", lido: str = "",
        fix: str | None = None, waivable: bool = True,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.campo = campo or kind
        self.esperado = esperado
        self.lido = lido
        self.fix = fix  # Entry field the operator can correct for this divergence
        self.waivable = waivable


class AccountMissing(BusinessException):
    """No registered account equals the invoice one; seen only after the note is saved."""


class UncertainOutcomeError(MegaRpaError):
    category = "uncertain"
