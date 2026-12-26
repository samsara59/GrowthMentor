"""P6: governed parameterized RSI via local, isolated LoRA/QLoRA adapters.

The production Brain is never hot-swapped. Base checkpoints are local-only and
read-only. Training, adapter review, and registration are separate explicit actions.
"""
from __future__ import annotations
from app.signoff_mode import guard_write_methods
from app.core.value_codec import (
    canonical_json as _json,
    clip_text as _clip,
    sha256_bytes as _sha_bytes,
    sha256_file as _sha_file,
)
from app.core.sqlite_utils import RSILedger

import hashlib
import importlib.metadata
import importlib.util
import json
import platform
import re
import sys
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

TRAIN_CONFIRMATION = "TRAIN_P6_PARAMETER_RSI"
VALID_SPLITS = {"train", "validation", "test"}
REQUIRED_RECORD_FIELDS = ("instruction", "output", "source_ref", "source_group")


def _adapter_fingerprint(path: Path) -> str:
    if not path.is_dir():
        raise ValueError("适配器目录不存在")
    files = []
    for item in sorted(p for p in path.rglob("*") if p.is_file()):
        stat = item.stat()
        files.append({
            "relative_path": item.relative_to(path).as_posix(),
            "size_bytes": stat.st_size,
            "sha256": _sha_file(item),
        })
    if not any(x["relative_path"] == "adapter_config.json" for x in files):
        raise ValueError("适配器缺少 adapter_config.json")
    if not any(x["relative_path"] in {"adapter_model.safetensors", "adapter_model.bin"} for x in files):
        raise ValueError("适配器缺少权重文件")
    return _sha_bytes(_json(files).encode("utf-8"))


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _estimate_parameters(config: dict) -> int | None:
    explicit = config.get("num_parameters") or config.get("n_parameters")
    if isinstance(explicit, int) and explicit > 0:
        return explicit
    hidden = config.get("hidden_size") or config.get("d_model") or config.get("n_embd")
    layers = config.get("num_hidden_layers") or config.get("n_layer") or config.get("num_layers")
    intermediate = config.get("intermediate_size") or config.get("n_inner")
    vocab = config.get("vocab_size")
    if not all(isinstance(x, int) and x > 0 for x in (hidden, layers)):
        return None
    intermediate = intermediate if isinstance(intermediate, int) and intermediate > 0 else 4 * hidden
    vocab = vocab if isinstance(vocab, int) and vocab > 0 else 0
    # Conservative decoder-only approximation; not a substitute for a model card.
    return int(layers * (4 * hidden * hidden + 3 * hidden * intermediate) + 2 * vocab * hidden)


def _model_manifest(model_dir: Path) -> dict:
    config_path = model_dir / "config.json"
    if not config_path.is_file():
        raise ValueError("本地模型目录缺少 config.json；不接受 Ollama blob/GGUF 目录作为训练检查点")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"模型 config.json 无法读取：{exc}") from exc
    weight_files = sorted(
        p for p in model_dir.rglob("*")
        if p.is_file() and (p.name.endswith(".safetensors") or p.name == "pytorch_model.bin")
    )
    if not weight_files:
        raise ValueError("本地模型目录未找到 .safetensors 或 pytorch_model.bin 权重文件")
    tokenizer_candidates = (
        "tokenizer.json", "tokenizer.model", "tokenizer_config.json", "vocab.json", "spiece.model"
    )
    tokenizer_files = [name for name in tokenizer_candidates if (model_dir / name).is_file()]
    if not tokenizer_files:
        raise ValueError("本地模型目录缺少 tokenizer 文件")
    files = [config_path, *(model_dir / name for name in tokenizer_files), *weight_files]
    manifest = []
    for path in files:
        stat = path.stat()
        manifest.append({
            "relative_path": path.relative_to(model_dir).as_posix(),
            "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "sha256": _sha_file(path) if path == config_path or path.name in tokenizer_files else None,
        })
    identity = _sha_bytes(_json(manifest).encode("utf-8"))
    return {
        "config": config,
        "model_type": str(config.get("model_type", "unknown")),
        "architectures": config.get("architectures", []),
        "estimated_parameters": _estimate_parameters(config),
        "manifest": manifest,
        "fingerprint": identity,
        "fingerprint_note": "config/tokenizer content hashes plus weight file size/mtime metadata; weight tensors are not fully hashed",
        "weight_files": [p.relative_to(model_dir).as_posix() for p in weight_files],
        "tokenizer_files": tokenizer_files,
    }


def inspect_environment() -> dict:
    result = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "torch": _package_version("torch"),
        "transformers": _package_version("transformers"),
        "peft": _package_version("peft"),
        "accelerate": _package_version("accelerate"),
        "bitsandbytes": _package_version("bitsandbytes"),
        "cuda_available": False,
        "gpu_name": None,
        "gpu_total_gb": 0.0,
        "gpu_free_gb": 0.0,
        "training_dependencies_ready": False,
        "training_mode": "blocked",
        "recommendation": "先完成本地模型与训练依赖检查；不会自动下载或安装依赖。",
        "block_reasons": [],
    }
    try:
        import torch
        result["cuda_available"] = bool(torch.cuda.is_available())
        if result["cuda_available"]:
            props = torch.cuda.get_device_properties(0)
            free_bytes, total_bytes = torch.cuda.mem_get_info(0)
            result["gpu_name"] = props.name
            result["gpu_total_gb"] = round(total_bytes / (1024 ** 3), 2)
            result["gpu_free_gb"] = round(free_bytes / (1024 ** 3), 2)
    except Exception as exc:
        result["block_reasons"].append(f"PyTorch/CUDA 检查失败：{type(exc).__name__}: {exc}")
    deps = all(_module_available(name) for name in ("torch", "transformers", "peft", "accelerate"))
    result["training_dependencies_ready"] = deps
    if not deps:
        result["block_reasons"].append("缺少 torch/transformers/peft/accelerate 中的一项或多项")
    if not result["cuda_available"]:
        result["block_reasons"].append("没有可用 CUDA GPU；P6 不在 CPU 上自动启动训练")
    if result["cuda_available"] and result["gpu_free_gb"] < 4.5:
        result["block_reasons"].append("当前可用显存低于 4.5 GB；请先停止 Ollama 中占用显存的模型并重新检查")
    if deps and result["cuda_available"] and result["gpu_free_gb"] >= 4.5:
        result["training_mode"] = "pending_model_check"
        result["recommendation"] = "训练条件初步满足；仍需按具体模型参数量和量化依赖做模型级预检查。"
    return result


class ParameterRSIStore(RSILedger):
    """Dedicated P6 ledger. Construction is read-only unless create=True."""

    def ensure_schema(self):
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS parameter_models_v1 (
                    model_id TEXT PRIMARY KEY, display_name TEXT NOT NULL, local_path TEXT NOT NULL,
                    model_type TEXT NOT NULL, estimated_parameters INTEGER, fingerprint TEXT NOT NULL,
                    manifest_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'registered',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS parameter_datasets_v1 (
                    dataset_id TEXT PRIMARY KEY, name TEXT NOT NULL, source_path TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL, records_count INTEGER NOT NULL,
                    train_count INTEGER NOT NULL, validation_count INTEGER NOT NULL, test_count INTEGER NOT NULL,
                    source_groups INTEGER NOT NULL, dataset_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'registered', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS parameter_examples_v1 (
                    example_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL, split TEXT NOT NULL,
                    source_ref TEXT NOT NULL, source_group TEXT NOT NULL, project_id TEXT NOT NULL,
                    instruction TEXT NOT NULL, input_text TEXT NOT NULL, output_text TEXT NOT NULL,
                    record_sha256 TEXT NOT NULL, FOREIGN KEY(dataset_id) REFERENCES parameter_datasets_v1(dataset_id)
                );
                CREATE INDEX IF NOT EXISTS parameter_examples_dataset_v1 ON parameter_examples_v1(dataset_id,split);
                CREATE TABLE IF NOT EXISTS parameter_runs_v1 (
                    run_id TEXT PRIMARY KEY, model_id TEXT NOT NULL, dataset_id TEXT NOT NULL,
                    config_json TEXT NOT NULL, status TEXT NOT NULL, output_dir TEXT NOT NULL,
                    metrics_json TEXT NOT NULL DEFAULT '{}', error_text TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, completed_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS parameter_adapters_v1 (
                    adapter_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, model_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL, adapter_path TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
                    baseline_test_loss REAL, final_test_loss REAL, status TEXT NOT NULL DEFAULT 'pending_review',
                    review_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS parameter_reviews_v1 (
                    review_id TEXT PRIMARY KEY, adapter_id TEXT NOT NULL, action TEXT NOT NULL,
                    note TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS parameter_events_v1 (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id TEXT NOT NULL,
                    action TEXT NOT NULL, details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def status(self) -> dict:
        result = {"database_exists": self.path.is_file(), "models": 0, "datasets": 0,
                  "examples": 0, "training_runs": 0, "adapters": 0,
                  "pending_review": 0, "approved_isolated": 0, "active_in_production": 0,
                  "production_model_changed": False}
        if not self.path.is_file():
            return result
        with closing(self.connect()) as db:
            for table, key in (("parameter_models_v1", "models"), ("parameter_datasets_v1", "datasets"),
                               ("parameter_examples_v1", "examples"), ("parameter_runs_v1", "training_runs"),
                               ("parameter_adapters_v1", "adapters")):
                result[key] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for row in db.execute("SELECT status,COUNT(*) n FROM parameter_adapters_v1 GROUP BY status"):
                if row["status"] == "pending_review":
                    result["pending_review"] = row["n"]
                elif row["status"] == "approved_isolated":
                    result["approved_isolated"] = row["n"]
        return result

    def list_models(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("SELECT model_id,display_name,local_path,model_type,estimated_parameters,fingerprint,status,created_at FROM parameter_models_v1 ORDER BY created_at DESC")]

    def list_datasets(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("SELECT dataset_id,name,source_path,source_sha256,records_count,train_count,validation_count,test_count,source_groups,dataset_sha256,status,created_at FROM parameter_datasets_v1 ORDER BY created_at DESC")]

    def list_adapters(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("SELECT * FROM parameter_adapters_v1 ORDER BY created_at DESC")]

    def add_model(self, display_name: str, local_path: str) -> dict:
        name = _clip(display_name, 100)
        if len(name) < 2:
            raise ValueError("模型名称至少 2 个字符")
        path = Path(local_path).expanduser().resolve()
        if not path.is_dir():
            raise ValueError("模型必须是本地 Hugging Face 模型目录；不支持 Ollama 模型名、GGUF 文件或远程下载")
        manifest = _model_manifest(path)
        existing = next((m for m in self.list_models() if m["fingerprint"] == manifest["fingerprint"]), None)
        if existing:
            return existing
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ensure_schema()
        model_id = "model_" + uuid.uuid4().hex[:20]
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO parameter_models_v1(model_id,display_name,local_path,model_type,estimated_parameters,fingerprint,manifest_json) VALUES(?,?,?,?,?,?,?)",
                       (model_id, name, str(path), manifest["model_type"], manifest["estimated_parameters"],
                        manifest["fingerprint"], _json(manifest)))
            db.execute("INSERT INTO parameter_events_v1(subject_id,action,details_json) VALUES(?,?,?)",
                       (model_id, "model_registered", _json({"path": str(path), "fingerprint": manifest["fingerprint"]})))
        return next(x for x in self.list_models() if x["model_id"] == model_id)

    def import_dataset(self, jsonl_path: str, name: str) -> dict:
        path = Path(jsonl_path).expanduser().resolve()
        if not path.is_file() or path.suffix.lower() != ".jsonl":
            raise ValueError("请提供本地存在的 .jsonl 文件")
        raw = path.read_bytes()
        if len(raw) > 20 * 1024 * 1024:
            raise ValueError("数据集超过 20 MB；请先拆分并分别审核")
        records = []
        seen = set()
        for line_no, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"第 {line_no} 行不是有效 JSON：{exc}") from exc
            if not isinstance(row, dict) or any(not row.get(k) for k in REQUIRED_RECORD_FIELDS):
                raise ValueError(f"第 {line_no} 行缺少 instruction/output/source_ref/source_group")
            if row.get("review_status") != "accepted" or row.get("actor_attribution") != "user" or row.get("privacy_reviewed") is not True:
                raise ValueError(f"第 {line_no} 行未通过本人归属、人工确认和隐私审核；拒绝进入训练集")
            instruction, output = _clip(row["instruction"], 4000), _clip(row["output"], 6000)
            if len(instruction) < 4 or len(output) < 4:
                raise ValueError(f"第 {line_no} 行 instruction/output 太短")
            combined = (instruction + "\n" + str(row.get("input", "")) + "\n" + output).casefold()
            if re.search(r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._-]{20,}|password\s*[:=])", combined, re.I):
                raise ValueError(f"第 {line_no} 行疑似包含 API Key、访问令牌或密码；拒绝导入")
            source_ref = _clip(row["source_ref"], 300)
            source_group = _clip(row["source_group"], 200)
            digest = _sha_bytes(_json({"instruction": instruction, "input": row.get("input", ""), "output": output, "source_ref": source_ref}).encode("utf-8"))
            if digest in seen:
                continue
            seen.add(digest)
            records.append({
                "instruction": instruction, "input": _clip(row.get("input", ""), 3000),
                "output": output, "source_ref": source_ref, "source_group": source_group,
                "project_id": _clip(row.get("project_id", "unknown"), 100), "digest": digest,
            })
        if len(records) < 30:
            raise ValueError(f"只有 {len(records)} 条去重后的合格样本；P6 训练准备至少需要 30 条")
        groups = sorted({r["source_group"] for r in records}, key=lambda x: hashlib.sha256(x.encode("utf-8")).hexdigest())
        if len(groups) < 5:
            raise ValueError("至少需要 5 个独立 source_group，按来源分组切分 train/validation/test，防止同源数据泄漏")
        train_n = max(3, int(len(groups) * 0.6))
        val_n = max(1, int(len(groups) * 0.2))
        if train_n + val_n >= len(groups):
            train_n = len(groups) - 2
            val_n = 1
        train_groups = set(groups[:train_n])
        val_groups = set(groups[train_n:train_n + val_n])
        split_counts = {"train": 0, "validation": 0, "test": 0}
        for row in records:
            if row["source_group"] in train_groups:
                row["split"] = "train"
            elif row["source_group"] in val_groups:
                row["split"] = "validation"
            else:
                row["split"] = "test"
            split_counts[row["split"]] += 1
        if split_counts["train"] < 20 or split_counts["validation"] < 5 or split_counts["test"] < 5:
            raise ValueError(f"按来源隔离切分后样本不足：{split_counts}；请增加独立来源组与真实样本")
        dataset_id = "ds_" + uuid.uuid4().hex[:20]
        dataset_sha = _sha_bytes(_json([{k: r[k] for k in ("digest", "split", "source_group")} for r in records]).encode("utf-8"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ensure_schema()
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO parameter_datasets_v1(dataset_id,name,source_path,source_sha256,records_count,train_count,validation_count,test_count,source_groups,dataset_sha256) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (dataset_id, _clip(name, 100) or path.stem, str(path), _sha_bytes(raw), len(records),
                        split_counts["train"], split_counts["validation"], split_counts["test"], len(groups), dataset_sha))
            for row in records:
                db.execute("INSERT INTO parameter_examples_v1(example_id,dataset_id,split,source_ref,source_group,project_id,instruction,input_text,output_text,record_sha256) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           ("ex_" + uuid.uuid4().hex[:20], dataset_id, row["split"], row["source_ref"], row["source_group"],
                            row["project_id"], row["instruction"], row["input"], row["output"], row["digest"]))
            db.execute("INSERT INTO parameter_events_v1(subject_id,action,details_json) VALUES(?,?,?)",
                       (dataset_id, "dataset_imported", _json({"counts": split_counts, "source_groups": len(groups), "sha256": dataset_sha})))
        return next(x for x in self.list_datasets() if x["dataset_id"] == dataset_id)

    def get_examples(self, dataset_id: str, split: str) -> list[dict]:
        if split not in VALID_SPLITS or not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            return [dict(x) for x in db.execute("SELECT * FROM parameter_examples_v1 WHERE dataset_id=? AND split=? ORDER BY example_id", (dataset_id, split))]


@guard_write_methods(
    "register_model",
    "import_dataset",
    "create_plan",
    "run_training",
    "review_adapter",
    "rollback_adapter",
)
class ParameterRSIService:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "data" / "superagent_parameter_rsi.db"
        self.store = ParameterRSIStore(self.db_path)

    def status(self) -> dict:
        result = self.store.status()
        result["environment"] = inspect_environment()
        result["base_model_policy"] = "local Hugging Face checkpoint only; Ollama GGUF/blob is inference-only"
        result["training_policy"] = "explicit user action; no auto-download; no production hot-swap"
        return result

    def snapshot(self) -> dict:
        return {"status": self.status(), "models": self.store.list_models(),
                "datasets": self.store.list_datasets(), "adapters": self.store.list_adapters()}

    def inspect_model(self, local_path: str) -> dict:
        path = Path(local_path).expanduser().resolve()
        if not path.is_dir():
            raise ValueError("模型路径必须是本地目录")
        manifest = _model_manifest(path)
        env = inspect_environment()
        params = manifest["estimated_parameters"]
        total_vram = env["gpu_total_gb"]
        free_vram = env["gpu_free_gb"]
        reasons = list(env["block_reasons"])
        quantized = False
        if env["bitsandbytes"] and env["cuda_available"]:
            try:
                import bitsandbytes  # noqa: F401
                from transformers import BitsAndBytesConfig  # noqa: F401
                quantized = True
            except Exception:
                quantized = False
        if params is None:
            reasons.append("无法从 config.json 估算模型参数量；需要人工检查模型架构")
        elif total_vram <= 8 and params > 1_500_000_000:
            reasons.append("当前 6–8 GB 显存档位不允许自动训练超过 1.5B 参数模型")
        elif total_vram <= 8 and params > 500_000_000 and not quantized:
            reasons.append("6–8 GB 显存训练超过 0.5B 参数模型需要可用的 bitsandbytes 4-bit QLoRA")
        if free_vram < 4.5:
            reasons.append("可用显存低于 4.5 GB；停止 Ollama 模型后重新检查")
        return {
            "local_path": str(path), "model_type": manifest["model_type"],
            "architectures": manifest["architectures"], "estimated_parameters": params,
            "estimated_parameters_b": round(params / 1e9, 3) if params else None,
            "fingerprint": manifest["fingerprint"], "fingerprint_note": manifest["fingerprint_note"],
            "environment": env, "qlora_available": quantized,
            "training_allowed_by_preflight": not reasons,
            "block_reasons": list(dict.fromkeys(reasons)),
            "recommendation": "6GB RTX 3060 优先从 <=0.5B 本地 HF 模型开始；1.5B 仅在 QLoRA 且空闲显存足够时考虑；4B/8B 不纳入本阶段训练目标。",
        }

    def register_model(self, display_name: str, local_path: str) -> dict:
        return ParameterRSIStore(self.db_path).add_model(display_name, local_path)

    def import_dataset(self, path: str, name: str) -> dict:
        return ParameterRSIStore(self.db_path).import_dataset(path, name)

    def create_plan(self, model_id: str, dataset_id: str, config: dict | None = None) -> dict:
        model = next((x for x in self.store.list_models() if x["model_id"] == model_id), None)
        dataset = next((x for x in self.store.list_datasets() if x["dataset_id"] == dataset_id), None)
        if model is None or dataset is None:
            raise ValueError("必须选择已经登记的本地模型和已审核数据集")
        config = config or {}
        rank = int(config.get("rank", 8))
        alpha = int(config.get("alpha", 16))
        epochs = int(config.get("epochs", 1))
        max_length = int(config.get("max_length", 512))
        lr = float(config.get("learning_rate", 0.0002))
        if rank not in (4, 8, 16) or alpha not in (8, 16, 32):
            raise ValueError("LoRA rank 仅允许 4/8/16，alpha 仅允许 8/16/32")
        if epochs not in (1, 2, 3) or max_length not in (256, 512, 768):
            raise ValueError("epochs 仅允许 1–3，max_length 仅允许 256/512/768")
        if not 1e-5 <= lr <= 5e-4:
            raise ValueError("learning_rate 必须在 1e-5 到 5e-4 之间")
        inspection = self.inspect_model(model["local_path"])
        if inspection["fingerprint"] != model["fingerprint"]:
            raise RuntimeError("基础模型文件自登记后发生变化；请重新登记并重新建立训练计划")
        return {
            "model": model, "dataset": dataset,
            "config": {"rank": rank, "alpha": alpha, "epochs": epochs, "max_length": max_length,
                        "learning_rate": lr, "per_device_train_batch_size": 1,
                        "gradient_accumulation_steps": 8, "gradient_checkpointing": True,
                        "local_files_only": True, "production_hot_swap": False},
            "preflight": inspection,
            "ready_to_train": bool(inspection["training_allowed_by_preflight"]),
            "note": "创建计划不会启动训练；真正训练必须单独执行并输入确认短语。",
        }

    def run_training(self, model_id: str, dataset_id: str, config: dict | None, confirmation: str) -> dict:
        if confirmation != TRAIN_CONFIRMATION:
            raise PermissionError(f"训练需要明确确认短语：{TRAIN_CONFIRMATION}")
        plan = self.create_plan(model_id, dataset_id, config)
        if not plan["ready_to_train"]:
            raise RuntimeError("训练预检查未通过：" + "；".join(plan["preflight"]["block_reasons"]))
        model = plan["model"]
        dataset = plan["dataset"]
        run_id = "run_" + uuid.uuid4().hex[:20]
        output_dir = self.root / "artifacts" / "parameter_rsi" / run_id / "adapter"
        cfg = plan["config"]
        store = ParameterRSIStore(self.db_path, create=True)
        with closing(store.connect()) as db, db:
            db.execute("INSERT INTO parameter_runs_v1(run_id,model_id,dataset_id,config_json,status,output_dir) VALUES(?,?,?,?,?,?)",
                       (run_id, model_id, dataset_id, _json(cfg), "running", str(output_dir)))
        try:
            from app.superagent.parameter_rsi_trainer import train_local_adapter
            train_examples = store.get_examples(dataset_id, "train")
            validation_examples = store.get_examples(dataset_id, "validation")
            test_examples = store.get_examples(dataset_id, "test")
            metrics = train_local_adapter(
                model_path=model["local_path"], train_examples=train_examples,
                validation_examples=validation_examples, test_examples=test_examples,
                output_dir=output_dir, config=cfg,
            )
            adapter_manifest = _adapter_fingerprint(output_dir)
            adapter_id = "adapter_" + uuid.uuid4().hex[:20]
            with closing(store.connect()) as db, db:
                db.execute("UPDATE parameter_runs_v1 SET status='trained_pending_review',metrics_json=?,completed_at=CURRENT_TIMESTAMP WHERE run_id=?",
                           (_json(metrics), run_id))
                db.execute("INSERT INTO parameter_adapters_v1(adapter_id,run_id,model_id,dataset_id,adapter_path,manifest_sha256,baseline_test_loss,final_test_loss,status) VALUES(?,?,?,?,?,?,?,?,?)",
                           (adapter_id, run_id, model_id, dataset_id, str(output_dir), adapter_manifest,
                            metrics.get("baseline_test_loss"), metrics.get("final_test_loss"), "pending_review"))
                db.execute("INSERT INTO parameter_events_v1(subject_id,action,details_json) VALUES(?,?,?)",
                           (adapter_id, "training_completed", _json({"run_id": run_id, "metrics": metrics})))
            return {"run_id": run_id, "adapter_id": adapter_id, "status": "pending_review", "metrics": metrics,
                    "adapter_path": str(output_dir), "production_model_changed": False}
        except Exception as exc:
            with closing(store.connect()) as db, db:
                db.execute("UPDATE parameter_runs_v1 SET status='failed',error_text=?,completed_at=CURRENT_TIMESTAMP WHERE run_id=?",
                           (_clip(f"{type(exc).__name__}: {exc}", 2000), run_id))
            raise

    def review_adapter(self, adapter_id: str, action: str, note: str) -> dict:
        if action not in {"approve", "reject"}:
            raise ValueError("审核动作仅允许 approve/reject")
        note = _clip(note, 1500)
        if len(note) < 8:
            raise ValueError("必须填写至少 8 个字符的人工评估理由")
        if not self.db_path.is_file():
            raise ValueError("P6 数据库不存在")
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT * FROM parameter_adapters_v1 WHERE adapter_id=?", (adapter_id,)).fetchone()
        if row is None or row["status"] != "pending_review":
            raise ValueError("适配器不存在或不处于待审核状态")
        adapter_path = Path(row["adapter_path"])
        try:
            current_adapter_fingerprint = _adapter_fingerprint(adapter_path)
        except ValueError as exc:
            raise RuntimeError(f"适配器文件不完整：{exc}") from exc
        if current_adapter_fingerprint != row["manifest_sha256"]:
            raise RuntimeError("适配器权重或配置在训练后发生变化；禁止批准")
        if action == "approve":
            base_loss, final_loss = row["baseline_test_loss"], row["final_test_loss"]
            if base_loss is None or final_loss is None or final_loss > base_loss * 1.02:
                raise ValueError("测试集损失超过基线 2% 或缺少评估数据；禁止批准")
            new_status = "approved_isolated"
        else:
            new_status = "rejected"
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE parameter_adapters_v1 SET status=?,review_note=? WHERE adapter_id=?",
                       (new_status, note, adapter_id))
            db.execute("INSERT INTO parameter_reviews_v1(review_id,adapter_id,action,note) VALUES(?,?,?,?)",
                       ("prev_" + uuid.uuid4().hex[:18], adapter_id, action, note))
            db.execute("INSERT INTO parameter_events_v1(subject_id,action,details_json) VALUES(?,?,?)",
                       (adapter_id, action, _json({"status": new_status, "note": note})))
        return next(x for x in self.store.list_adapters() if x["adapter_id"] == adapter_id)

    def rollback_adapter(self, adapter_id: str, note: str) -> dict:
        if not self.db_path.is_file():
            raise ValueError("P6 数据库不存在")
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT * FROM parameter_adapters_v1 WHERE adapter_id=?", (adapter_id,)).fetchone()
        if row is None or row["status"] != "approved_isolated":
            raise ValueError("只能撤销已批准的隔离适配器")
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE parameter_adapters_v1 SET status='withdrawn',review_note=? WHERE adapter_id=?",
                       (_clip(note, 1000), adapter_id))
            db.execute("INSERT INTO parameter_events_v1(subject_id,action,details_json) VALUES(?,?,?)",
                       (adapter_id, "withdrawn", _json({"note": _clip(note, 1000)})))
        return next(x for x in self.store.list_adapters() if x["adapter_id"] == adapter_id)
