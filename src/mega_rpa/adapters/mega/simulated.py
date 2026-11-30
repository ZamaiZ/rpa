"""Fictitious adapter for exercising local orchestration paths only."""

from __future__ import annotations

from enum import Enum

from ...errors import UncertainOutcomeError
from .base import MegaUi, PlannedAction, UiCallError, UiSnapshot


class SimulationScenario(str, Enum):
    SUCCESS = "success"
    TIMEOUT = "timeout"
    SESSION_EXPIRED = "session-expired"
    UNEXPECTED_RESPONSE = "unexpected-response"
    UNCERTAIN = "uncertain"


class SimulatedMegaUi(MegaUi):
    def __init__(self, scenario: SimulationScenario) -> None:
        self.scenario = scenario
        self.perform_calls = 0

    def inspect(self) -> UiSnapshot:
        if self.scenario is SimulationScenario.SESSION_EXPIRED:
            return UiSnapshot("session-expired", confirmed=True)
        return UiSnapshot("simulator-ready", confirmed=True)

    def perform(self, action: PlannedAction) -> UiSnapshot:
        self.perform_calls += 1
        if self.scenario is SimulationScenario.SESSION_EXPIRED:
            raise UiCallError("Sessão simulada expirada antes da ação.", effect_may_have_been_sent=False)
        if self.scenario is SimulationScenario.TIMEOUT:
            raise UiCallError("Timeout simulado após envio possível.", effect_may_have_been_sent=True)
        if self.scenario is SimulationScenario.UNCERTAIN:
            raise UncertainOutcomeError("Resultado simulado sem confirmação.")
        if self.scenario is SimulationScenario.UNEXPECTED_RESPONSE:
            return UiSnapshot("unexpected-simulated-state", confirmed=False)
        return UiSnapshot("simulated-confirmed", confirmed=True, reference="SIMULATED-ONLY")
