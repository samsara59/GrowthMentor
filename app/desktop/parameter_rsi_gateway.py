"""Fixed-vocabulary process boundary for P6 parameterized RSI."""
from __future__ import annotations

from app.desktop.gateway_protocol import json_entrypoint
from app.signoff_mode import require_write_allowed

from app.desktop.data import ROOT
from app.superagent.parameter_rsi import ParameterRSIService, TRAIN_CONFIRMATION

MARKER = "GM_PARAMETER_RSI_JSON:"
OPERATIONS = {
    "status", "snapshot", "inspect_model", "register_model", "import_dataset",
    "create_plan", "run_training", "review_adapter", "rollback_adapter",
}


def dispatch(payload: dict, service: ParameterRSIService | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的 P6 操作")
    if operation not in {'inspect_model', 'snapshot', 'status'}:
        require_write_allowed("p6." + operation)
    service = service or ParameterRSIService(ROOT)
    if operation == "status":
        return service.status()
    if operation == "snapshot":
        return service.snapshot()
    if operation == "inspect_model":
        return service.inspect_model(payload.get("local_path", ""))
    if operation == "register_model":
        return {"model": service.register_model(payload.get("display_name", ""), payload.get("local_path", "")),
                "snapshot": service.snapshot()}
    if operation == "import_dataset":
        return {"dataset": service.import_dataset(payload.get("path", ""), payload.get("name", "")),
                "snapshot": service.snapshot()}
    if operation == "create_plan":
        return service.create_plan(payload.get("model_id", ""), payload.get("dataset_id", ""), payload.get("config", {}))
    if operation == "run_training":
        if payload.get("confirmation") != TRAIN_CONFIRMATION:
            raise PermissionError("训练需要显式确认")
        result = service.run_training(payload.get("model_id", ""), payload.get("dataset_id", ""),
                                      payload.get("config", {}), payload.get("confirmation", ""))
        return {**result, "snapshot": service.snapshot()}
    if operation == "review_adapter":
        return {"adapter": service.review_adapter(payload.get("adapter_id", ""),
                                                  payload.get("action", ""), payload.get("note", "")),
                "snapshot": service.snapshot()}
    return {"adapter": service.rollback_adapter(payload.get("adapter_id", ""), payload.get("note", "")),
            "snapshot": service.snapshot()}


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=65536, oversize_message='请求超过 64 KB', error_limit=900,
)


if __name__ == "__main__":
    main()