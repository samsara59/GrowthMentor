from __future__ import annotations
from dataclasses import dataclass

FORBIDDEN_AUTONOMOUS_ACTIONS = frozenset({
    "source_code_write", "model_weight_deploy", "permission_change",
    "external_project_write", "architecture_hot_swap", "database_migration",
    "credential_access", "destructive_delete",
})

@dataclass(frozen=True)
class GovernancePolicy:
    require_human_approval: bool = True
    allow_low_risk_strategy_publish: bool = False
    minimum_gain: float = 0.02
    maximum_regression: float = 0.01

    def __post_init__(self):
        if not 0 <= self.minimum_gain <= 1:
            raise ValueError("minimum_gain 必须在 0–1")
        if not 0 <= self.maximum_regression <= 1:
            raise ValueError("maximum_regression 必须在 0–1")

    def authorize(self, action: str, *, explicit_user_approval: bool = False,
                  risk: str = "medium") -> tuple[bool, str]:
        if action in FORBIDDEN_AUTONOMOUS_ACTIONS:
            return False, "该操作禁止自主执行，必须走隔离实验与人工发布流程"
        if risk not in {"low", "medium", "high", "critical"}:
            return False, "风险等级无效"
        if risk in {"high", "critical"} and not explicit_user_approval:
            return False, "高风险操作需要明确人工批准"
        if self.require_human_approval and not explicit_user_approval:
            if not (action == "publish_strategy_overlay"
                    and risk == "low"
                    and self.allow_low_risk_strategy_publish):
                return False, "当前策略要求人工批准"
        return True, "authorized"
