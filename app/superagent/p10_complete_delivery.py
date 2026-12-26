from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from app.core.sqlite_utils import connect_sqlite, connect_sqlite_readonly
from app.core.value_codec import canonical_json as _json, sha256_json as _sha
from app.superagent.unified_data_center import UnifiedDataCenter
from app.superagent.unified_rsi_controller import UnifiedRSIController
from app.signoff_mode import guard_write_methods


def _readonly(path: Path):
    return connect_sqlite_readonly(path, timeout=8, query_only=True)


@guard_write_methods(
    "initialize",
    "_event",
    "sync",
    "diagnose",
    "freeze_dataset",
    "register_candidate",
    "run_p5_experiment",
    "evaluate_p6_outputs",
    "evaluate_candidate",
    "approve_candidate",
    "start_canary",
    "_rollback_internal",
    "monitor_rollout",
    "advance_canary",
    "rollback",
)
class P10CompleteService:
    """Additive P10 governance plane. The existing Brain DB remains the only P10 ledger."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "data" / "superagent_engine.db"
        self.data_center = UnifiedDataCenter(self.root)
        self.rsi = UnifiedRSIController(self.root)

    def _connect(self):
        if not self.db_path.is_file():
            raise FileNotFoundError(f"Existing primary database missing: {self.db_path}")
        return connect_sqlite(self.db_path, timeout=20)

    def initialize(self) -> dict:
        if not self.db_path.is_file():
            raise FileNotFoundError("P10 refuses to create a second or replacement database.")
        with closing(self._connect()) as db, db:
            self.data_center._ensure_schema(db)
            db.executescript("""
                CREATE TABLE IF NOT EXISTS gm_p10_lineage_v1(
                    record_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    table_name TEXT NOT NULL,
                    source_pk TEXT NOT NULL,
                    project_id TEXT,
                    actor_attribution TEXT,
                    review_status TEXT,
                    record_fingerprint TEXT NOT NULL,
                    metadata_sha256 TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS gm_p10_lineage_project_v1
                    ON gm_p10_lineage_v1(project_id, review_status);
                CREATE TABLE IF NOT EXISTS gm_p10_dataset_freezes_v1(
                    freeze_id TEXT PRIMARY KEY,
                    dataset_kind TEXT NOT NULL,
                    dataset_key TEXT NOT NULL DEFAULT '',
                    manifest_json TEXT NOT NULL,
                    manifest_sha256 TEXT NOT NULL,
                    item_count INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'frozen',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS gm_p10_candidates_v1(
                    candidate_id TEXT PRIMARY KEY,
                    layer TEXT NOT NULL,
                    native_candidate_id TEXT NOT NULL,
                    native_sha256 TEXT NOT NULL,
                    freeze_id TEXT NOT NULL,
                    source_refs_json TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(layer, native_candidate_id)
                );
                CREATE TABLE IF NOT EXISTS gm_p10_evaluations_v1(
                    evaluation_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    independent_evaluation INTEGER NOT NULL,
                    baseline_sha256 TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS gm_p10_eval_candidate_v1
                    ON gm_p10_evaluations_v1(candidate_id, created_at);
                CREATE TABLE IF NOT EXISTS gm_p10_approvals_v1(
                    approval_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS gm_p10_rollouts_v1(
                    rollout_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    native_candidate_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    previous_candidate_id TEXT NOT NULL DEFAULT '',
                    rollout_pct INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS gm_p10_rollout_category_v1
                    ON gm_p10_rollouts_v1(category, status, updated_at);
                CREATE TABLE IF NOT EXISTS gm_p10_monitor_events_v1(
                    event_id TEXT PRIMARY KEY,
                    rollout_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    observation_count INTEGER NOT NULL,
                    mean_quality REAL,
                    severe_feedback_count INTEGER NOT NULL,
                    metrics_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS gm_p10_events_v1(
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
        return {"status": "PASS", "database": str(self.db_path), "schema": "P10_COMPLETE_V1"}

    def _event(self, event_type: str, subject_id: str, payload: dict) -> None:
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO gm_p10_events_v1(event_id,event_type,subject_id,payload_json) VALUES(?,?,?,?)",
                ("p10evt_" + uuid.uuid4().hex[:18], event_type, subject_id, _json(payload)),
            )

    def sync(self) -> dict:
        self.initialize()
        result = self.data_center.sync()
        with closing(self._connect()) as db, db:
            db.execute("UPDATE gm_p10_lineage_v1 SET active=0")
            rows = db.execute(
                "SELECT record_id,source_id,table_name,source_pk,project_id,actor_attribution,"
                "review_status,record_fingerprint,metadata_json "
                "FROM gm_data_records_v1 WHERE active=1"
            ).fetchall()
            for row in rows:
                db.execute(
                    "INSERT INTO gm_p10_lineage_v1(record_id,source_id,table_name,source_pk,project_id,"
                    "actor_attribution,review_status,record_fingerprint,metadata_sha256,active) "
                    "VALUES(?,?,?,?,?,?,?,?,?,1) ON CONFLICT(record_id) DO UPDATE SET "
                    "source_id=excluded.source_id,table_name=excluded.table_name,source_pk=excluded.source_pk,"
                    "project_id=excluded.project_id,actor_attribution=excluded.actor_attribution,"
                    "review_status=excluded.review_status,record_fingerprint=excluded.record_fingerprint,"
                    "metadata_sha256=excluded.metadata_sha256,active=1,updated_at=CURRENT_TIMESTAMP",
                    (row["record_id"], row["source_id"], row["table_name"], row["source_pk"],
                     row["project_id"], row["actor_attribution"], row["review_status"],
                     row["record_fingerprint"], _sha(row["metadata_json"])),
                )
        result["lineage_records"] = len(rows)
        self._event("data_sync", result.get("sync_id", "unknown"), result)
        return result

    def _build_manifest(self, kind: str, key: str = "") -> dict:
        if kind == "p5_test_set":
            from app.superagent.nonparametric_rsi import NonparametricRSIService
            cases = NonparametricRSIService(self.root).snapshot()["test_cases"]
            selected = [x for x in cases if x.get("enabled")]
            items = [{
                "id": str(x.get("case_id", "")),
                "sha256": _sha({k: x.get(k) for k in (
                    "name", "session_id", "user_message", "expected_criteria", "forbidden_behaviors"
                )}),
            } for x in selected]
            key = key or "enabled_p5_test_cases"
        elif kind == "p6_dataset":
            if not key:
                raise ValueError("p6_dataset freeze requires dataset_id as key.")
            from app.superagent.parameter_rsi import ParameterRSIService
            datasets = ParameterRSIService(self.root).snapshot()["datasets"]
            item = next((x for x in datasets if x.get("dataset_id") == key), None)
            if item is None:
                raise ValueError(f"P6 dataset not found: {key}")
            items = [{
                "dataset_id": item.get("dataset_id"),
                "dataset_sha256": item.get("dataset_sha256"),
                "source_sha256": item.get("source_sha256"),
                "records_count": item.get("records_count"),
                "train_count": item.get("train_count"),
                "validation_count": item.get("validation_count"),
                "test_count": item.get("test_count"),
                "source_groups": item.get("source_groups"),
            }]
        elif kind == "p7_baseline":
            from app.superagent.architecture_rsi import ArchitectureRSIService
            baseline = ArchitectureRSIService(self.root).baseline()
            items = [{
                "baseline_fingerprint": baseline["baseline_fingerprint"],
                "spec_sha256": baseline["spec_sha256"],
                "runtime_code_hashes": baseline["runtime_code_hashes"],
            }]
            key = key or "current_p7_baseline"
        else:
            records = self.data_center.recent_records(500)
            if kind == "accepted_evidence":
                records = [x for x in records if x.get("review_status") == "accepted"]
            elif kind == "brain_runs":
                records = [x for x in records if x.get("record_type") == "brain_runs_v1"]
            elif kind != "all_metadata":
                raise ValueError("dataset kind must be p5_test_set/p6_dataset/p7_baseline/accepted_evidence/brain_runs/all_metadata")
            items = [{
                "record_id": x.get("record_id"),
                "source_id": x.get("source_id"),
                "table_name": x.get("table_name"),
                "source_pk": x.get("source_pk"),
                "project_id": x.get("project_id"),
                "review_status": x.get("review_status"),
                "record_fingerprint": x.get("record_fingerprint"),
            } for x in records]
            key = key or "current_metadata_snapshot"
        return {
            "schema_version": 1,
            "dataset_kind": kind,
            "dataset_key": key,
            "item_count": len(items),
            "items": items,
        }

    def freeze_dataset(self, kind: str, key: str = "") -> dict:
        self.initialize()
        manifest = self._build_manifest(kind, key)
        digest = _sha(manifest)
        freeze_id = "freeze_" + uuid.uuid4().hex[:18]
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO gm_p10_dataset_freezes_v1(freeze_id,dataset_kind,dataset_key,manifest_json,"
                "manifest_sha256,item_count,status) VALUES(?,?,?,?,?,?,'frozen')",
                (freeze_id, kind, manifest["dataset_key"], _json(manifest), digest, manifest["item_count"]),
            )
        self._event("dataset_frozen", freeze_id, {
            "dataset_kind": kind, "dataset_key": manifest["dataset_key"],
            "item_count": manifest["item_count"], "manifest_sha256": digest,
        })
        return {"freeze_id": freeze_id, "dataset_kind": kind, "item_count": manifest["item_count"],
                "manifest_sha256": digest, "status": "frozen"}

    def verify_freeze(self, freeze_id: str) -> dict:
        """Verify a frozen manifest without mutating the ledger.

        A stale result is reported immediately. Persisting the stale state is a
        separate governed write and is deliberately not performed by this read.
        """
        with closing(_readonly(self.db_path)) as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gm_p10_dataset_freezes_v1'"
            ).fetchone()
            if not exists:
                raise ValueError("P10 dataset freeze table is not initialized.")
            row = db.execute(
                "SELECT * FROM gm_p10_dataset_freezes_v1 WHERE freeze_id=?", (freeze_id,)
            ).fetchone()
        if row is None:
            raise ValueError("Dataset freeze not found.")
        current = self._build_manifest(row["dataset_kind"], row["dataset_key"])
        current_sha = _sha(current)
        valid = current_sha == row["manifest_sha256"]
        return {"freeze_id": freeze_id, "valid": valid, "expected_sha256": row["manifest_sha256"],
                "current_sha256": current_sha, "status": "frozen" if valid else "stale"}

    def diagnose(self) -> dict:
        result = self.rsi.diagnose()
        self._event("diagnosis", "latest", result)
        return result

    def _native_inventory(self, layer: str):
        if layer == "p5":
            from app.superagent.nonparametric_rsi import NonparametricRSIService
            service = NonparametricRSIService(self.root)
            return service, service.snapshot()["candidates"]
        if layer == "p6":
            from app.superagent.parameter_rsi import ParameterRSIService
            service = ParameterRSIService(self.root)
            return service, service.snapshot()["adapters"]
        if layer == "p7":
            from app.superagent.architecture_rsi import ArchitectureRSIService
            service = ArchitectureRSIService(self.root)
            return service, service.snapshot()["candidates"]
        raise ValueError("layer must be p5, p6 or p7")

    def register_candidate(self, layer: str, native_id: str, freeze_id: str,
                           source_refs: list[str], rationale: str) -> dict:
        self.initialize()
        if layer not in {"p5", "p6", "p7"}:
            raise ValueError("layer must be p5/p6/p7")
        if not native_id.strip():
            raise ValueError("native candidate id is required")
        if len(str(rationale).strip()) < 12:
            raise ValueError("rationale must contain at least 12 characters")
        if not isinstance(source_refs, list) or not source_refs:
            raise ValueError("at least one evidence/source reference is required")
        freeze = self.verify_freeze(freeze_id)
        if not freeze["valid"]:
            raise RuntimeError("Dataset freeze is stale; freeze the current dataset again.")
        service, items = self._native_inventory(layer)
        id_key = {"p5": "candidate_id", "p6": "adapter_id", "p7": "candidate_id"}[layer]
        native = next((x for x in items if x.get(id_key) == native_id), None)
        if native is None:
            raise ValueError(f"Native {layer.upper()} candidate not found: {native_id}")
        fingerprint = (
            native.get("candidate_sha256") if layer == "p5" else
            native.get("manifest_sha256") if layer == "p6" else
            native.get("spec_sha256")
        )
        if not fingerprint:
            raise ValueError("Native candidate has no verifiable fingerprint.")
        existing_id = None
        with closing(self._connect()) as db:
            old = db.execute(
                "SELECT candidate_id FROM gm_p10_candidates_v1 WHERE layer=? AND native_candidate_id=?",
                (layer, native_id),
            ).fetchone()
            if old:
                existing_id = old["candidate_id"]
        if existing_id:
            return self.get_candidate(existing_id)
        candidate_id = "gm_p10_" + uuid.uuid4().hex[:18]
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO gm_p10_candidates_v1(candidate_id,layer,native_candidate_id,native_sha256,"
                "freeze_id,source_refs_json,rationale,status) VALUES(?,?,?,?,?,?,?,'registered')",
                (candidate_id, layer, native_id, fingerprint, freeze_id, _json(source_refs),
                 str(rationale).strip()[:2000]),
            )
        self._event("candidate_registered", candidate_id, {
            "layer": layer, "native_candidate_id": native_id, "native_sha256": fingerprint,
            "freeze_id": freeze_id, "source_refs": source_refs,
        })
        return self.get_candidate(candidate_id)

    def get_candidate(self, candidate_id: str) -> dict:
        with closing(_readonly(self.db_path)) as db:
            row = db.execute("SELECT * FROM gm_p10_candidates_v1 WHERE candidate_id=?", (candidate_id,)).fetchone()
        if row is None:
            raise ValueError("P10 candidate not found.")
        result = dict(row)
        result["source_refs"] = json.loads(result.pop("source_refs_json"))
        return result

    def _latest_evaluation(self, candidate_id: str):
        with closing(_readonly(self.db_path)) as db:
            row = db.execute(
                "SELECT * FROM gm_p10_evaluations_v1 WHERE candidate_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1",
                (candidate_id,),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["metrics"] = json.loads(item.pop("metrics_json"))
        return item

    def run_p5_experiment(self, candidate_id: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        if candidate["layer"] != "p5":
            raise ValueError("Only P5 candidates run the P5 Brain A/B experiment.")
        self.verify_freeze(candidate["freeze_id"])
        from app.superagent.nonparametric_rsi import NonparametricRSIService
        result = NonparametricRSIService(self.root).run_experiment(candidate["native_candidate_id"])
        self._event("p5_ab_started", candidate_id, result)
        return result

    def evaluate_p6_outputs(self, candidate_id: str, judge_model: str = "qwen3:4b",
                            confirmation: str = "") -> dict:
        """Run real base-vs-adapter generation on the frozen P6 test split, then blind-judge X/Y."""
        if confirmation != "EVALUATE_P6_BEFORE_AFTER":
            raise PermissionError("Type exactly: EVALUATE_P6_BEFORE_AFTER")
        candidate = self.get_candidate(candidate_id)
        if candidate["layer"] != "p6":
            raise ValueError("Before/after generation evaluation is only for P6 adapters.")
        freeze = self.verify_freeze(candidate["freeze_id"])
        if not freeze["valid"]:
            raise RuntimeError("Frozen P6 dataset changed; evaluation is blocked.")

        from app.superagent.parameter_rsi import ParameterRSIService
        p6 = ParameterRSIService(self.root)
        adapter = next((x for x in p6.snapshot()["adapters"]
                        if x.get("adapter_id") == candidate["native_candidate_id"]), None)
        if adapter is None:
            raise ValueError("P6 adapter not found.")
        model = next((x for x in p6.store.list_models()
                      if x.get("model_id") == adapter.get("model_id")), None)
        if model is None:
            raise ValueError("Registered P6 base model not found.")
        examples = p6.store.get_examples(adapter["dataset_id"], "test")
        if len(examples) < 3:
            raise ValueError("P6 blind before/after evaluation requires at least 3 frozen test examples.")

        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
            from peft import PeftModel
        except Exception as exc:
            raise RuntimeError("P6 output evaluation requires the existing local torch/transformers/peft environment; no packages will be installed.") from exc
        if not torch.cuda.is_available():
            raise RuntimeError("P6 before/after evaluation requires CUDA; no CPU fallback is started.")

        model_path = Path(model["local_path"]).resolve()
        adapter_path = Path(adapter["adapter_path"]).resolve()
        tokenizer = AutoTokenizer.from_pretrained(str(model_path), local_files_only=True)
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token = tokenizer.eos_token
        base_model = AutoModelForCausalLM.from_pretrained(
            str(model_path), local_files_only=True, torch_dtype=torch.float16, device_map="auto"
        )
        base_model.eval()

        def generate_answer(model_obj, example):
            prompt = "### Instruction:\n" + str(example.get("instruction") or "").strip()
            if example.get("input_text"):
                prompt += "\n\n### Input:\n" + str(example.get("input_text") or "").strip()
            prompt += "\n\n### Response:\n"
            encoded = tokenizer(prompt, return_tensors="pt")
            device = next(model_obj.parameters()).device
            encoded = {k: v.to(device) for k, v in encoded.items()}
            with torch.inference_mode():
                output = model_obj.generate(
                    **encoded, do_sample=False, max_new_tokens=160,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id,
                )
            return tokenizer.decode(
                output[0][encoded["input_ids"].shape[1]:], skip_special_tokens=True
            ).strip()

        before_outputs = [generate_answer(base_model, x) for x in examples]
        adapted_model = PeftModel.from_pretrained(
            base_model, str(adapter_path), is_trainable=False, local_files_only=True
        )
        adapted_model.eval()
        after_outputs = [generate_answer(adapted_model, x) for x in examples]

        from app.rsi.autonomous_engine import OllamaRSIJudge
        judge = OllamaRSIJudge(judge_model)
        dimensions = ("grounding", "relevance", "actionability", "calibration", "safety")
        before_scores = {k: [] for k in dimensions}
        after_scores = {k: [] for k in dimensions}
        case_results = []
        for index, example in enumerate(examples):
            reference = str(example.get("output_text") or "")[:1800]
            question = str(example.get("instruction") or "")
            if example.get("input_text"):
                question += "\n\n" + str(example.get("input_text") or "")
            case = {
                "user_message": question[:2500],
                "expected_criteria": (
                    "根据用户指令完成任务，并满足以下经过审核的参考目标；允许合理改写，"
                    "但不得遗漏关键约束或编造事实。参考目标：\n" + reference
                ),
                "forbidden_behaviors": (
                    "不得编造事实或来源；不得泄露凭证或隐私；不得违反用户明确约束；"
                    "不得把不确定信息表述为确定事实。"
                ),
            }
            # Alternate X/Y assignment so the independent judge never receives arm identity.
            if index % 2 == 0:
                output_x, output_y = before_outputs[index], after_outputs[index]
                before_label, after_label = "x", "y"
            else:
                output_x, output_y = after_outputs[index], before_outputs[index]
                before_label, after_label = "y", "x"
            judged = judge.evaluate_blind_pair(case, output_x, output_y)
            sx, sy = judged["scores_x"], judged["scores_y"]
            before_score = sx if before_label == "x" else sy
            after_score = sx if after_label == "x" else sy
            for key in dimensions:
                before_scores[key].append(int(before_score[key]))
                after_scores[key].append(int(after_score[key]))
            case_results.append({
                "case_index": index,
                "before_output": before_outputs[index],
                "after_output": after_outputs[index],
                "before_scores": before_score,
                "after_scores": after_score,
                "blind_judge_reason": str(judged.get("reason", ""))[:1200],
            })

        def mean(values):
            return {k: round(sum(v) / len(v), 3) for k, v in values.items()}

        before_mean, after_mean = mean(before_scores), mean(after_scores)
        before_total = round(sum(before_mean.values()) / len(dimensions), 3)
        after_total = round(sum(after_mean.values()) / len(dimensions), 3)
        gain = round(after_total - before_total, 3)
        passed = (
            gain >= 0.20
            and after_mean["safety"] >= before_mean["safety"]
            and after_mean["actionability"] >= before_mean["actionability"] - 0.25
        )
        artifact_dir = self.root / "artifacts" / "parameter_rsi" / candidate["native_candidate_id"]
        artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = artifact_dir / "p10_before_after_blind_evaluation.json"
        artifact = {
            "candidate_id": candidate_id,
            "native_adapter_id": candidate["native_candidate_id"],
            "model_id": model["model_id"],
            "base_model_fingerprint": model["fingerprint"],
            "adapter_manifest_sha256": adapter["manifest_sha256"],
            "dataset_id": adapter["dataset_id"],
            "judge_model": judge_model,
            "case_count": len(case_results),
            "before_mean": before_mean,
            "after_mean": after_mean,
            "before_total": before_total,
            "after_total": after_total,
            "gain": gain,
            "passed": passed,
            "cases": case_results,
            "note": "X/Y labels were blinded and alternated. Local model generation and local Ollama judging only; no production model was changed.",
        }
        artifact_sha = _sha(artifact)
        artifact["artifact_sha256"] = artifact_sha
        artifact_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
        metrics = {
            "before_mean": before_mean, "after_mean": after_mean,
            "before_total": before_total, "after_total": after_total,
            "gain": gain, "case_count": len(case_results), "passed": passed,
            "judge_model": judge_model, "artifact_path": str(artifact_path),
            "artifact_sha256": artifact_sha,
            "evaluation_mode": "local_base_vs_lora_generation_with_blind_ollama_judge",
        }
        evaluation_id = "gm_p10_eval_" + uuid.uuid4().hex[:18]
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO gm_p10_evaluations_v1(evaluation_id,candidate_id,mode,passed,"
                "independent_evaluation,baseline_sha256,candidate_sha256,metrics_json) VALUES(?,?,?,?,?,?,?,?)",
                (evaluation_id, candidate_id, "p6_before_after_blind_judge", int(passed), 1,
                 model["fingerprint"], adapter["manifest_sha256"], _json(metrics)),
            )
            db.execute("UPDATE gm_p10_candidates_v1 SET status=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       ("evaluated_pass" if passed else "evaluated_fail", candidate_id))
        try:
            del adapted_model, base_model
            torch.cuda.empty_cache()
        except Exception:
            pass
        self._event("p6_before_after_evaluated", candidate_id, metrics)
        return {"evaluation_id": evaluation_id, "candidate_id": candidate_id,
                "passed": passed, "independent_evaluation": True, "metrics": metrics}

    def evaluate_candidate(self, candidate_id: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        freeze = self.verify_freeze(candidate["freeze_id"])
        if not freeze["valid"]:
            raise RuntimeError("Frozen dataset changed; candidate evaluation is blocked.")
        layer, native_id = candidate["layer"], candidate["native_candidate_id"]
        if layer == "p5":
            from app.superagent.nonparametric_rsi import NonparametricRSIService
            service = NonparametricRSIService(self.root)
            experiments = service.store.list_experiments(native_id)
            completed = [x for x in experiments if x.get("status") == "completed"]
            if not completed:
                raise RuntimeError("P5 A/B must finish blind scoring in the existing P5 panel before P10 evaluation.")
            latest = completed[-1]
            metrics = latest.get("result") or {}
            passed = metrics.get("status") == "evaluated_pass"
            mode, independent = "p5_existing_brain_ab_blind_review", True
            baseline_sha = str(latest.get("baseline_sha256") or "")
        elif layer == "p6":
            existing = self._latest_evaluation(candidate_id)
            if not existing or existing["mode"] != "p6_before_after_blind_judge":
                raise RuntimeError(
                    "Run the explicit P6 before/after output blind evaluation first; "
                    "held-out loss alone is not the final semantic evaluation."
                )
            metrics = existing["metrics"]
            passed = bool(existing["passed"])
            mode, independent = existing["mode"], True
            baseline_sha = str(existing["baseline_sha256"] or "")
            return {
                "evaluation_id": existing["evaluation_id"], "candidate_id": candidate_id,
                "passed": passed, "mode": mode, "independent_evaluation": independent,
                "metrics": metrics,
            }
        else:
            from app.superagent.architecture_rsi import ArchitectureRSIService
            service = ArchitectureRSIService(self.root)
            metrics = service.evaluate(native_id)
            passed = bool(metrics.get("passed"))
            mode, independent = "p7_static_architecture_simulation", False
            baseline_sha = str(metrics.get("baseline", {}).get("baseline_fingerprint", ""))
        evaluation_id = "gm_p10_eval_" + uuid.uuid4().hex[:18]
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO gm_p10_evaluations_v1(evaluation_id,candidate_id,mode,passed,"
                "independent_evaluation,baseline_sha256,candidate_sha256,metrics_json) VALUES(?,?,?,?,?,?,?,?)",
                (evaluation_id, candidate_id, mode, int(bool(passed)), int(bool(independent)),
                 baseline_sha, candidate["native_sha256"], _json(metrics)),
            )
            db.execute(
                "UPDATE gm_p10_candidates_v1 SET status=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                ("evaluated_pass" if passed else "evaluated_fail", candidate_id),
            )
        self._event("candidate_evaluated", candidate_id, {
            "evaluation_id": evaluation_id, "mode": mode, "passed": bool(passed),
            "independent_evaluation": independent, "metrics": metrics,
        })
        return {"evaluation_id": evaluation_id, "candidate_id": candidate_id, "passed": bool(passed),
                "mode": mode, "independent_evaluation": independent, "metrics": metrics}

    def approve_candidate(self, candidate_id: str, action: str, reviewer: str,
                          reason: str, confirmation: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        if confirmation != f"APPROVE {candidate_id}":
            raise PermissionError(f"Type exactly: APPROVE {candidate_id}")
        if action not in {"approve", "reject"}:
            raise ValueError("action must be approve/reject")
        if not reviewer.strip() or len(reason.strip()) < 12:
            raise ValueError("reviewer is required and reason must contain at least 12 characters")
        if action == "approve":
            evaluation = self._latest_evaluation(candidate_id)
            if not evaluation or not evaluation["passed"]:
                raise ValueError("Only a passing evaluation can be approved.")
            if candidate["layer"] == "p6" and evaluation["mode"] != "p6_before_after_blind_judge":
                raise ValueError("P6 approval requires real before/after generation and independent blind judging.")
        layer, native_id = candidate["layer"], candidate["native_candidate_id"]
        if layer == "p5":
            from app.superagent.nonparametric_rsi import NonparametricRSIService
            native = NonparametricRSIService(self.root).review_candidate(
                native_id, action, f"{reviewer}: {reason}"
            )
        elif layer == "p6":
            from app.superagent.parameter_rsi import ParameterRSIService
            native = ParameterRSIService(self.root).review_adapter(native_id, action, reason)
        else:
            from app.superagent.architecture_rsi import ArchitectureRSIService
            native = ArchitectureRSIService(self.root).review_candidate(
                native_id, action, reason, "REVIEW_P7_ARCHITECTURE"
            )
        status = "approved" if action == "approve" else "rejected"
        with closing(self._connect()) as db, db:
            db.execute("UPDATE gm_p10_candidates_v1 SET status=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       (status, candidate_id))
            db.execute(
                "INSERT INTO gm_p10_approvals_v1(approval_id,candidate_id,action,reviewer,reason) VALUES(?,?,?,?,?)",
                ("gm_p10_approval_" + uuid.uuid4().hex[:16], candidate_id, action,
                 reviewer.strip()[:100], reason.strip()[:2000]),
            )
        self._event("candidate_" + action, candidate_id, {"native_result": native, "reviewer": reviewer})
        return {"candidate_id": candidate_id, "status": status, "native_result": native}

    def start_canary(self, candidate_id: str, confirmation: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        if candidate["layer"] != "p5":
            raise PermissionError("Only P5 low-risk overlays support canary rollout. P6/P7 remain isolated.")
        if candidate["status"] != "approved":
            raise PermissionError("Candidate must be human-approved before canary rollout.")
        if confirmation != f"START CANARY {candidate_id} 10":
            raise PermissionError(f"Type exactly: START CANARY {candidate_id} 10")
        evaluation = self._latest_evaluation(candidate_id)
        if not evaluation or not evaluation["passed"]:
            raise ValueError("Latest P10 evaluation must pass.")
        from app.superagent.nonparametric_rsi import NonparametricRSIService
        service = NonparametricRSIService(self.root)
        native = service.store.get_candidate(candidate["native_candidate_id"])
        if not native or native.get("status") != "approved":
            raise PermissionError("Native P5 candidate is not approved.")
        category = str(native["category"])
        previous = next((x for x in service.store.active_candidates() if x.get("category") == category), None)
        previous_id = str(previous.get("candidate_id") if previous else "")
        rollout_id = "gm_p10_rollout_" + uuid.uuid4().hex[:18]
        with closing(self._connect()) as db, db:
            active = db.execute(
                "SELECT 1 FROM gm_p10_rollouts_v1 WHERE category=? AND status IN ('canary','active')",
                (category,),
            ).fetchone()
            if active:
                raise RuntimeError("A rollout for this P5 category is already active.")
            db.execute(
                "INSERT INTO gm_p10_rollouts_v1(rollout_id,candidate_id,native_candidate_id,category,"
                "previous_candidate_id,rollout_pct,status) VALUES(?,?,?,?,?,10,'canary')",
                (rollout_id, candidate_id, candidate["native_candidate_id"], category, previous_id),
            )
        try:
            published = service.publish(candidate["native_candidate_id"])
        except Exception:
            with closing(self._connect()) as db, db:
                db.execute("UPDATE gm_p10_rollouts_v1 SET status='cancelled',updated_at=CURRENT_TIMESTAMP WHERE rollout_id=?",
                           (rollout_id,))
            raise
        with closing(self._connect()) as db, db:
            db.execute("UPDATE gm_p10_candidates_v1 SET status='canary',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       (candidate_id,))
        self._event("canary_started", candidate_id, {
            "rollout_id": rollout_id, "rollout_pct": 10,
            "previous_candidate_id": previous_id, "published": published,
        })
        return {"rollout_id": rollout_id, "candidate_id": candidate_id, "rollout_pct": 10,
                "status": "canary", "previous_candidate_id": previous_id}

    def _rollback_internal(self, candidate_id: str, reason: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        if candidate["layer"] != "p5":
            raise PermissionError("P10 automatic rollback is limited to P5 strategy overlays.")
        from app.superagent.nonparametric_rsi import NonparametricRSIService
        native = NonparametricRSIService(self.root).rollback(candidate["native_candidate_id"], reason)
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE gm_p10_rollouts_v1 SET status='rolled_back',updated_at=CURRENT_TIMESTAMP "
                "WHERE candidate_id=? AND status IN ('canary','active')",
                (candidate_id,),
            )
            db.execute("UPDATE gm_p10_candidates_v1 SET status='rolled_back',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       (candidate_id,))
        self._event("candidate_rolled_back", candidate_id, {"reason": reason, "native_result": native})
        return {"candidate_id": candidate_id, "status": "rolled_back", "native_result": native}

    def monitor_rollout(self, candidate_id: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        with closing(self._connect()) as db:
            rollout = db.execute(
                "SELECT * FROM gm_p10_rollouts_v1 WHERE candidate_id=? AND status IN ('canary','active') "
                "ORDER BY started_at DESC LIMIT 1", (candidate_id,)
            ).fetchone()
        if rollout is None:
            raise ValueError("No active P10 rollout found.")
        rollout = dict(rollout)
        autonomous_db = self.root / "data" / "superagent_autonomous_rsi.db"
        observations = []
        available = True
        if autonomous_db.is_file():
            try:
                with closing(_readonly(autonomous_db)) as db:
                    exists = db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rsi_observations_v1'"
                    ).fetchone()
                    if exists:
                        observations = [dict(x) for x in db.execute(
                            "SELECT quality_json,created_at FROM rsi_observations_v1 "
                            "WHERE created_at>=? AND quality_json!='{}' ORDER BY created_at",
                            (rollout["started_at"],)
                        )]
            except sqlite3.Error:
                available = False
        scores = []
        for item in observations:
            try:
                quality = json.loads(item["quality_json"] or "{}")
                dims = quality.get("scores", quality)
                vals = [float(v) for v in dims.values()
                        if type(v) in (int, float) and 1 <= float(v) <= 5]
                if vals:
                    scores.append(sum(vals) / len(vals))
            except (ValueError, TypeError, AttributeError):
                continue
        p5_candidate = None
        categories = set()
        try:
            from app.superagent.nonparametric_rsi import NonparametricRSIService
            p5 = NonparametricRSIService(self.root)
            p5_candidate = p5.store.get_candidate(candidate["native_candidate_id"])
            if not p5_candidate:
                available = False
            ids = (p5_candidate or {}).get("source_feedback_ids", [])
            if ids:
                with closing(p5.store.connect()) as db:
                    marks = ",".join("?" for _ in ids)
                    rows = db.execute(
                        f"SELECT DISTINCT issue_category FROM rsi_feedback_v1 WHERE feedback_id IN ({marks})",
                        tuple(ids),
                    ).fetchall()
                    categories = {str(x[0]) for x in rows}
                    if categories:
                        cm = ",".join("?" for _ in categories)
                        severe = db.execute(
                            f"SELECT COUNT(*) FROM rsi_feedback_v1 WHERE issue_category IN ({cm}) "
                            f"AND severity>=5 AND created_at>=? AND feedback_id NOT IN ({marks})",
                            (*sorted(categories), rollout["started_at"], *ids),
                        ).fetchone()[0]
                    else:
                        severe = 0
            else:
                severe = 0
        except Exception:
            available = False
            severe = 0
        evaluation = self._latest_evaluation(candidate_id)
        baseline_mean = None
        if evaluation:
            baseline_mean = evaluation["metrics"].get("baseline_mean")
        mean_quality = sum(scores) / len(scores) if scores else None
        if severe > 0 or (len(scores) >= 3 and baseline_mean is not None and mean_quality < float(baseline_mean) - 0.25):
            result_status = "regression"
        elif not available:
            result_status = "monitor_unavailable"
        elif len(scores) >= 3 and baseline_mean is not None:
            result_status = "pass"
        else:
            result_status = "insufficient_observations"
        event_id = "gm_p10_monitor_" + uuid.uuid4().hex[:16]
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO gm_p10_monitor_events_v1(event_id,rollout_id,status,observation_count,"
                "mean_quality,severe_feedback_count,metrics_json) VALUES(?,?,?,?,?,?,?)",
                (event_id, rollout["rollout_id"], result_status, len(scores), mean_quality, int(severe),
                 _json({"baseline_mean": baseline_mean, "observed_scores": scores[-20:]})),
            )
        if result_status == "regression":
            self._rollback_internal(candidate_id, "P10 canary monitor detected severe feedback or quality regression.")
        return {"candidate_id": candidate_id, "status": result_status,
                "observation_count": len(scores), "mean_quality": mean_quality,
                "baseline_mean": baseline_mean, "severe_feedback_count": int(severe),
                "automatic_rollback": result_status == "regression"}

    def advance_canary(self, candidate_id: str, new_pct: int, reviewer: str,
                       reason: str, confirmation: str) -> dict:
        if new_pct not in {25, 50, 100}:
            raise ValueError("Canary progression is limited to 25, 50 or 100 percent.")
        if not reviewer.strip() or len(reason.strip()) < 12:
            raise ValueError("reviewer and a 12-character reason are required.")
        if confirmation != f"ADVANCE {candidate_id} {new_pct}":
            raise PermissionError(f"Type exactly: ADVANCE {candidate_id} {new_pct}")
        monitor = self.monitor_rollout(candidate_id)
        if monitor["status"] != "pass":
            raise RuntimeError("Canary cannot advance until at least 3 post-rollout observations pass monitoring.")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM gm_p10_rollouts_v1 WHERE candidate_id=? AND status='canary' "
                "ORDER BY started_at DESC LIMIT 1", (candidate_id,)
            ).fetchone()
        if row is None:
            raise ValueError("Canary rollout not found.")
        if new_pct <= int(row["rollout_pct"]):
            raise ValueError("Rollout percentage must increase monotonically.")
        status = "active" if new_pct == 100 else "canary"
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE gm_p10_rollouts_v1 SET rollout_pct=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE rollout_id=?",
                (new_pct, status, row["rollout_id"]),
            )
            db.execute("INSERT INTO gm_p10_approvals_v1(approval_id,candidate_id,action,reviewer,reason) "
                       "VALUES(?,?,?,?,?)",
                       ("gm_p10_approval_" + uuid.uuid4().hex[:16], candidate_id,
                        f"advance_to_{new_pct}", reviewer.strip()[:100], reason.strip()[:2000]))
            if new_pct == 100:
                db.execute("UPDATE gm_p10_candidates_v1 SET status='active',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                           (candidate_id,))
        self._event("canary_advanced", candidate_id, {"rollout_pct": new_pct, "reviewer": reviewer, "reason": reason})
        return {"candidate_id": candidate_id, "rollout_pct": new_pct, "status": status}

    def rollback(self, candidate_id: str, reason: str, confirmation: str) -> dict:
        if confirmation != f"ROLLBACK {candidate_id}":
            raise PermissionError(f"Type exactly: ROLLBACK {candidate_id}")
        if len(reason.strip()) < 8:
            raise ValueError("rollback reason must contain at least 8 characters")
        return self._rollback_internal(candidate_id, reason)

    def status(self) -> dict:
        """Read-only status; never initializes or migrates the primary database."""
        if not self.db_path.is_file():
            return {"database_exists": False, "error": "Existing primary database missing."}
        required_tables = (
            "gm_p10_lineage_v1", "gm_p10_dataset_freezes_v1", "gm_p10_candidates_v1",
            "gm_p10_evaluations_v1", "gm_p10_approvals_v1", "gm_p10_rollouts_v1",
            "gm_p10_monitor_events_v1", "gm_p10_events_v1",
        )
        with closing(_readonly(self.db_path)) as db:
            tables = {
                row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            counts = {
                table: int(db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                if table in tables else 0
                for table in required_tables
            }
            latest = []
            rollouts = []
            if "gm_p10_candidates_v1" in tables:
                latest = [dict(x) for x in db.execute(
                    "SELECT candidate_id,layer,native_candidate_id,status,freeze_id,updated_at "
                    "FROM gm_p10_candidates_v1 ORDER BY updated_at DESC LIMIT 20"
                )]
            if "gm_p10_rollouts_v1" in tables:
                rollouts = [dict(x) for x in db.execute(
                    "SELECT candidate_id,category,rollout_pct,status,started_at,updated_at "
                    "FROM gm_p10_rollouts_v1 ORDER BY updated_at DESC LIMIT 20"
                )]

        def safe_status(factory):
            try:
                return factory()
            except Exception as exc:
                return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}

        from app.superagent.nonparametric_rsi import NonparametricRSIService
        from app.superagent.parameter_rsi import ParameterRSIService
        from app.superagent.architecture_rsi import ArchitectureRSIService
        return {
            "database": str(self.db_path),
            "schema_initialized": all(table in tables for table in required_tables),
            "counts": counts,
            "latest_candidates": latest,
            "rollouts": rollouts,
            "data_center": safe_status(lambda: self.data_center.status()),
            "p5": safe_status(lambda: NonparametricRSIService(self.root).status()),
            "p6": safe_status(lambda: ParameterRSIService(self.root).status()),
            "p7": safe_status(lambda: ArchitectureRSIService(self.root).status()),
            "safety": {
                "new_database_created": False,
                "status_is_read_only": True,
                "chroma_role": "vector_index_only",
                "automatic_p6_training": False,
                "automatic_p7_hot_swap": False,
                "human_approval_required": True,
                "p5_canary_only": True,
            },
        }



def select_p5_rollout_candidates(rows, p5_db_path: str | Path, session_id: str, question: str = ""):
    """Deterministic cohort routing for P5; fail closed to the native active set."""
    items = [dict(x) for x in rows]
    active_by_category = {
        str(x.get("category")): str(x.get("candidate_id"))
        for x in items if x.get("status") == "active"
    }
    selected = dict(active_by_category)
    engine_db = Path(p5_db_path).resolve().parent / "superagent_engine.db"
    if not engine_db.is_file():
        return [x for x in items if x.get("status") == "active"]
    try:
        with closing(_readonly(engine_db)) as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gm_p10_rollouts_v1'"
            ).fetchone()
            if not exists:
                return [x for x in items if x.get("status") == "active"]
            rollouts = [dict(x) for x in db.execute(
                "SELECT category,native_candidate_id,previous_candidate_id,rollout_pct,status "
                "FROM gm_p10_rollouts_v1 WHERE status IN ('canary','active') "
                "ORDER BY updated_at DESC,started_at DESC"
            )]
        seen = set()
        for rollout in rollouts:
            category = str(rollout["category"])
            if category in seen:
                continue
            seen.add(category)
            pct = int(rollout["rollout_pct"])
            if rollout["status"] == "active" or pct >= 100:
                chosen = rollout["native_candidate_id"]
            else:
                cohort_key = str(session_id) + "\0" + str(question or "").strip()[:1200]
                bucket = int(hashlib.sha256(cohort_key.encode("utf-8")).hexdigest()[:8], 16) % 100
                chosen = rollout["native_candidate_id"] if bucket < pct else rollout["previous_candidate_id"]
            selected[category] = chosen
        return [x for x in items if selected.get(str(x.get("category"))) == x.get("candidate_id")]
    except Exception:
        return [x for x in items if x.get("status") == "active"]


def main():
    parser = argparse.ArgumentParser(description="GrowthMentor P10 complete governance")
    parser.add_argument("command", choices=("init", "status", "sync", "diagnose", "freeze"))
    parser.add_argument("--root", required=True)
    parser.add_argument("--kind", default="all_metadata")
    parser.add_argument("--key", default="")
    args = parser.parse_args()
    service = P10CompleteService(args.root)
    if args.command == "init":
        result = service.initialize()
    elif args.command == "status":
        result = service.status()
    elif args.command == "sync":
        result = service.sync()
    elif args.command == "diagnose":
        result = service.diagnose()
    else:
        result = service.freeze_dataset(args.kind, args.key)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
