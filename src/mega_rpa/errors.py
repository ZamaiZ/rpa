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


class AccountMissing(BusinessException):
    """No registered account equals the invoice one; seen only after the note is saved."""


class UncertainOutcomeError(MegaRpaError):
    category = "uncertain"
