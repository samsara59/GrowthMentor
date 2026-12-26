from __future__ import annotations

from growthmentor.core.enums import RSIStage
from growthmentor.domain.entities import EvaluationGate


_ALLOWED = {
    RSIStage.IDLE: {RSIStage.OBSERVE},
    RSIStage.OBSERVE: {RSIStage.ANALYZE, RSIStage.HOLD},
    RSIStage.ANALYZE: {RSIStage.GENERATE, RSIStage.HOLD},
    RSIStage.GENERATE: {RSIStage.EVALUATE, RSIStage.HOLD},
    RSIStage.EVALUATE: {RSIStage.DECIDE, RSIStage.HOLD, RSIStage.REJECTED},
    RSIStage.DECIDE: {RSIStage.RELEASED, RSIStage.HOLD, RSIStage.REJECTED},
    RSIStage.RELEASED: {RSIStage.MONITOR},
    RSIStage.MONITOR: {RSIStage.OBSERVE, RSIStage.ROLLBACK},
    RSIStage.ROLLBACK: {RSIStage.OBSERVE},
    RSIStage.HOLD: {RSIStage.OBSERVE},
    RSIStage.REJECTED: {RSIStage.OBSERVE},
}


class InvalidRSITransition(ValueError):
    pass


def transition(current: RSIStage, target: RSIStage) -> RSIStage:
    if target not in _ALLOWED.get(current, set()):
        raise InvalidRSITransition(f"Transition not allowed: {current} -> {target}")
    return target


def release_gate(gate: EvaluationGate) -> bool:
    return (
        gate.passed
        and not gate.regression_detected
        and gate.lineage_complete
        and gate.permissions_ok
        and gate.sample_count > 0
        and bool(gate.evaluator_version)
    )
