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


class UncertainOutcomeError(MegaRpaError):
    category = "uncertain"
