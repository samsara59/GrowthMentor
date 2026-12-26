"""Fixed-vocabulary process boundary for P5 nonparametric RSI."""
from __future__ import annotations
from app.core.paths import get_data_dir

from app.desktop.gateway_protocol import json_entrypoint
from app.signoff_mode import require_write_allowed

from app.desktop.data import ROOT
from app.superagent.nonparametric_rsi import NonparametricRSIService

MARKER = "GM_NONPARAMETRIC_RSI_JSON:"
OPERATIONS = {
    "status", "snapshot", "add_feedback", "add_test_case", "create_candidate",
    "run_experiment", "blind_outputs", "score_blind_output", "review_candidate",
    "publish", "rollback",
}


def dispatch(payload: dict, service: NonparametricRSIService | None = None, *, audit_bridge=None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的 P5 操作")
    if operation not in {'blind_outputs', 'snapshot', 'status'}:
        require_write_allowed("p5." + operation)
    using_default_service = service is None
    service = service or NonparametricRSIService(ROOT)

    def sync_kernel_audit():
        nonlocal audit_bridge
        try:
            if audit_bridge is None and using_default_service:
                from app.superagent_kernel.ledger import KernelLedger
                from app.superagent_kernel.p5_bridge import P5GovernanceBridge
                ledger = KernelLedger(get_data_dir(root=ROOT) / "kernel_diagnostics" / "superagent_kernel.db")
                audit_bridge = P5GovernanceBridge(ROOT, ledger)
            if audit_bridge is None:
                return None
            return audit_bridge.sync_events()
        except Exception as exc:
            return {
                "available": False,
                "synced": 0,
                "warnings": [f"{type(exc).__name__}: {str(exc)[:300]}"],
            }

    if operation == "status":
        return service.status()
    if operation == "snapshot":
        return {"snapshot": service.snapshot()}
    if operation == "add_feedback":
        result = service.add_feedback(payload.get("fields", {}))
        return {"feedback": result, "snapshot": service.snapshot(),
                "kernel_audit_sync": sync_kernel_audit()}
    if operation == "add_test_case":
        result = service.add_test_case(payload.get("fields", {}))
        return {"test_case": result, "snapshot": service.snapshot()}
    if operation == "create_candidate":
        result = service.create_candidate(payload.get("fields", {}))
        return {"candidate": result, "snapshot": service.snapshot(),
                "kernel_audit_sync": sync_kernel_audit()}
    if operation == "run_experiment":
        candidate_id = payload.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id.startswith("cand_"):
            raise ValueError("必须选择有效策略候选")
        try:
            result = service.run_experiment(candidate_id)
        except Exception:
            sync_kernel_audit()
            raise
        return {"experiment": result, "outputs": service.blind_outputs(result["experiment_id"]),
                "snapshot": service.snapshot(), "kernel_audit_sync": sync_kernel_audit()}
    if operation == "blind_outputs":
        experiment_id = payload.get("experiment_id")
        if not isinstance(experiment_id, str) or not experiment_id.startswith("exp_"):
            raise ValueError("必须选择有效评估实验")
        return {"outputs": service.blind_outputs(experiment_id), "snapshot": service.snapshot()}
    if operation == "score_blind_output":
        result = service.score_blind_output(
            payload.get("experiment_id", ""), payload.get("case_id", ""),
            payload.get("scores_x", {}), payload.get("scores_y", {}),
            payload.get("note", ""),
        )
        return {"score_result": result,
                "outputs": service.blind_outputs(payload.get("experiment_id", "")),
                "snapshot": service.snapshot(), "kernel_audit_sync": sync_kernel_audit()}
    if operation == "review_candidate":
        candidate_id = payload.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id.startswith("cand_"):
            raise ValueError("必须选择有效策略候选")
        action = payload.get("action")
        if action not in {"approve", "reject"}:
            raise ValueError("审核动作仅允许 approve/reject")
        result = service.review_candidate(candidate_id, action, payload.get("note", ""))
        return {"candidate": result, "snapshot": service.snapshot(),
                "kernel_audit_sync": sync_kernel_audit()}
    if operation == "publish":
        candidate_id = payload.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id.startswith("cand_"):
            raise ValueError("必须选择有效策略候选")
        result = service.publish(candidate_id)
        return {"candidate": result, "snapshot": service.snapshot(),
                "kernel_audit_sync": sync_kernel_audit()}
    candidate_id = payload.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.startswith("cand_"):
        raise ValueError("必须选择有效策略候选")
    result = service.rollback(candidate_id, payload.get("note", ""))
    return {"rollback": result, "snapshot": service.snapshot(),
            "kernel_audit_sync": sync_kernel_audit()}


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=65536, oversize_message='请求超过 64 KB', error_limit=700,
)


if __name__ == "__main__":
    main()
