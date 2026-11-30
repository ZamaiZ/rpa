"""Local orchestration for dry-run and fictitious Mega scenarios."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence

from ..adapters.mega.base import PlannedAction, UiCallError
from ..adapters.mega.simulated import SimulatedMegaUi, SimulationScenario
from ..config import AppConfig
from ..domain.models import (
    ErrorCategory,
    RunMode,
    RunResult,
    RunStatus,
    WorkItem,
)
from ..domain.validation import validate_required
from ..errors import UncertainOutcomeError
from ..persistence.ledger import RunLedger

logger = logging.getLogger("mega_rpa.application")


class Application:
    def __init__(self, config: AppConfig, ledger: RunLedger) -> None:
        self.config = config
        self.ledger = ledger

    def dry_run(
        self,
        item: WorkItem,
        *,
        document_issues: Sequence[str] = (),
        document_refs: Sequence[tuple[str, int]] = (),
    ) -> RunResult:
        run_id = self.ledger.create(RunMode.DRY_RUN, item.item_id)
        logger.info("run_started", extra={"run_id": run_id, "mode": RunMode.DRY_RUN.value, "item_id": item.item_id})
        for file_sha256, page_count in document_refs:
            self.ledger.add_document_reference(run_id, file_sha256, page_count)
        self.ledger.transition(run_id, RunStatus.ANALYZING, stage="analise_local")
        validation_issues = validate_required(item.fields, self.config.required_fields)
        reasons = [issue.message for issue in validation_issues]
        reasons.extend(document_issues)
        if reasons:
            category = ErrorCategory.DOCUMENT if document_issues else ErrorCategory.VALIDATION
            self.ledger.transition(run_id, RunStatus.PENDING, category=category)
            logger.info(
                "run_finished",
                extra={"run_id": run_id, "mode": RunMode.DRY_RUN.value, "status": RunStatus.PENDING.value},
            )
            return RunResult(
                run_id,
                RunMode.DRY_RUN,
                RunStatus.PENDING,
                item.item_id,
                "Simulação local pendente; nenhum dado foi enviado ao Mega.",
                error_category=category,
                details={"reasons": reasons, "planned_mega_actions": None},
            )
        self.ledger.transition(run_id, RunStatus.READY, stage="validacao_local")
        logger.info(
            "run_finished",
            extra={"run_id": run_id, "mode": RunMode.DRY_RUN.value, "status": RunStatus.READY.value},
        )
        return RunResult(
            run_id,
            RunMode.DRY_RUN,
            RunStatus.READY,
            item.item_id,
            "Entrada local validada; roteiro do Mega depende do Gate 0.",
            last_confirmed_stage="validacao_local",
            details={"planned_mega_actions": None, "gate": "0"},
        )

    def simulate(self, scenario: SimulationScenario) -> RunResult:
        item_id = f"SIM-{uuid.uuid4().hex[:8].upper()}"
        run_id = self.ledger.create(RunMode.SIMULATED, item_id)
        logger.info(
            "run_started",
            extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "item_id": item_id},
        )
        self.ledger.transition(run_id, RunStatus.ANALYZING, stage="entrada_ficticia")
        self.ledger.transition(run_id, RunStatus.READY, stage="precondicoes_simuladas")
        adapter = SimulatedMegaUi(scenario)
        snapshot = adapter.inspect()
        if snapshot.state == "session-expired":
            self.ledger.transition(
                run_id,
                RunStatus.BLOCKED,
                category=ErrorCategory.SESSION,
            )
            logger.warning(
                "run_blocked",
                extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "status": RunStatus.BLOCKED.value},
            )
            return RunResult(
                run_id,
                RunMode.SIMULATED,
                RunStatus.BLOCKED,
                item_id,
                "Sessão expirada no cenário fictício; nenhuma ação foi enviada.",
                last_confirmed_stage="precondicoes_simuladas",
                error_category=ErrorCategory.SESSION,
                details={"perform_calls": adapter.perform_calls},
            )

        self.ledger.transition(run_id, RunStatus.EXECUTING)
        try:
            result = adapter.perform(PlannedAction("simulated_effect"))
        except UiCallError as exc:
            if exc.effect_may_have_been_sent:
                self.ledger.transition(
                    run_id,
                    RunStatus.UNCERTAIN,
                    stage="efeito_ficticio",
                    category=ErrorCategory.UNCERTAIN,
                    confirmed=False,
                )
                logger.warning(
                    "run_uncertain",
                    extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "status": RunStatus.UNCERTAIN.value},
                )
                return RunResult(
                    run_id,
                    RunMode.SIMULATED,
                    RunStatus.UNCERTAIN,
                    item_id,
                    "Resultado fictício incerto; não houve repetição automática.",
                    last_confirmed_stage="precondicoes_simuladas",
                    error_category=ErrorCategory.UNCERTAIN,
                    details={"perform_calls": adapter.perform_calls},
                )
            self.ledger.transition(
                run_id,
                RunStatus.BLOCKED,
                category=ErrorCategory.INTERFACE,
            )
            logger.warning(
                "run_blocked",
                extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "status": RunStatus.BLOCKED.value},
            )
            return RunResult(
                run_id,
                RunMode.SIMULATED,
                RunStatus.BLOCKED,
                item_id,
                "Falha anterior a qualquer efeito fictício.",
                last_confirmed_stage="precondicoes_simuladas",
                error_category=ErrorCategory.INTERFACE,
                details={"perform_calls": adapter.perform_calls},
            )
        except UncertainOutcomeError:
            self.ledger.transition(
                run_id,
                RunStatus.UNCERTAIN,
                stage="efeito_ficticio",
                category=ErrorCategory.UNCERTAIN,
                confirmed=False,
            )
            logger.warning(
                "run_uncertain",
                extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "status": RunStatus.UNCERTAIN.value},
            )
            return RunResult(
                run_id,
                RunMode.SIMULATED,
                RunStatus.UNCERTAIN,
                item_id,
                "Resultado fictício incerto; não houve repetição automática.",
                last_confirmed_stage="precondicoes_simuladas",
                error_category=ErrorCategory.UNCERTAIN,
                details={"perform_calls": adapter.perform_calls},
            )

        if not result.confirmed:
            self.ledger.transition(
                run_id,
                RunStatus.UNCERTAIN,
                stage="efeito_ficticio",
                category=ErrorCategory.UNCERTAIN,
                confirmed=False,
            )
            logger.warning(
                "run_uncertain",
                extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "status": RunStatus.UNCERTAIN.value},
            )
            return RunResult(
                run_id,
                RunMode.SIMULATED,
                RunStatus.UNCERTAIN,
                item_id,
                "Resposta fictícia inesperada; não houve repetição automática.",
                last_confirmed_stage="precondicoes_simuladas",
                error_category=ErrorCategory.UNCERTAIN,
                details={"perform_calls": adapter.perform_calls},
            )

        self.ledger.transition(run_id, RunStatus.COMPLETED, stage="confirmacao_simulada")
        logger.info(
            "run_finished",
            extra={"run_id": run_id, "mode": RunMode.SIMULATED.value, "status": RunStatus.COMPLETED.value},
        )
        return RunResult(
            run_id,
            RunMode.SIMULATED,
            RunStatus.COMPLETED,
            item_id,
            "Cenário fictício concluído; nenhum Mega foi aberto.",
            last_confirmed_stage="confirmacao_simulada",
            details={"simulated_reference": result.reference, "perform_calls": adapter.perform_calls},
        )

    def supervised(self, item: WorkItem) -> RunResult:
        blockers = [
            "fluxo de negócio ainda não aprovado (Gate 0)",
            "prova técnica do Orion ainda não concluída (Gate 1)",
            "adaptador real do Mega não está implementado",
        ]
        if not self.config.supervised_ready:
            blockers.insert(0, "configuração segura não libera escrita")
        if not self.config.idempotency_fields:
            blockers.insert(0, "campos da chave de idempotência não foram definidos")

        # A blocked preflight does not reserve a business key. A later approved run
        # must not be treated as a duplicate of this no-op safety refusal.
        run_id = self.ledger.create(RunMode.SUPERVISED, item.item_id)
        self.ledger.transition(run_id, RunStatus.BLOCKED, category=ErrorCategory.CONFIGURATION)
        logger.warning(
            "supervised_blocked",
            extra={"run_id": run_id, "mode": RunMode.SUPERVISED.value, "item_id": item.item_id},
        )
        return RunResult(
            run_id,
            RunMode.SUPERVISED,
            RunStatus.BLOCKED,
            item.item_id,
            "Execução supervisionada bloqueada; nenhuma ação foi enviada.",
            error_category=ErrorCategory.CONFIGURATION,
            details={"blockers": blockers},
        )
