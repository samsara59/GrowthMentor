from __future__ import annotations

import json
import math
import time
import uuid
from contextlib import closing
from typing import Any, Callable, Mapping, Protocol

from .contracts import RSIProposal, EvaluationResult
from .rsi import RSIOrchestrator
from app.core.value_codec import sha256_text as _sha

_ALLOWED_LEVELS = {"L1", "L2", "L3"}
_ALLOWED_ARTIFACT_TYPES = {"strategy_spec", "workflow_spec", "model_adapter_spec"}
_ID_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:-")

def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def _valid_id(value: str, name: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 128 or any(c not in _ID_CHARS for c in value):
        raise ValueError(f"{name} 格式无效")
    return value

def _bounded_tree(value: Any, *, depth: int = 0) -> None:
    if depth > 12:
        raise ValueError("JSON payload 嵌套深度不能超过 12")
    if value is None or isinstance(value, (str, bool, int)):
        if isinstance(value, str) and len(value) > 20000:
            raise ValueError("字符串字段过长")
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("不允许 NaN/Infinity")
        return
    if isinstance(value, list):
        if len(value) > 1000:
            raise ValueError("数组元素不能超过 1000")
        for item in value:
            _bounded_tree(item, depth=depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > 200:
            raise ValueError("对象字段不能超过 200")
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 200:
                raise ValueError("JSON 对象键无效")
            _bounded_tree(item, depth=depth + 1)
        return
    raise TypeError(f"只允许 JSON 类型，收到 {type(value).__name__}")

class CaseEvaluator(Protocol):
    evaluator_id: str
    def evaluate_case(self, artifact: Mapping[str, Any], case: Mapping[str, Any]) -> Mapping[str, Any]: ...

class EvolutionStore:
    """Append-only experiment registry. It stores JSON specs and evaluation metadata only."""
    def __init__(self, ledger):
        self.ledger = ledger
        self.ledger.initialize()
        with closing(self.ledger._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS rsi_artifacts_p4(
                version_id TEXT PRIMARY KEY, target TEXT NOT NULL, artifact_type TEXT NOT NULL,
                payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                parent_version TEXT, created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rsi_datasets_p4(
                dataset_id TEXT PRIMARY KEY, description TEXT NOT NULL, cases_json TEXT NOT NULL,
                cases_sha256 TEXT NOT NULL, sample_count INTEGER NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rsi_evaluation_runs_p4(
                run_id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL, dataset_id TEXT NOT NULL,
                dataset_sha256 TEXT NOT NULL, baseline_version TEXT NOT NULL,
                candidate_version TEXT NOT NULL, evaluator_id TEXT NOT NULL,
                baseline_score REAL NOT NULL, candidate_score REAL NOT NULL,
                gain REAL NOT NULL, sample_count INTEGER NOT NULL,
                regression_json TEXT NOT NULL, passed INTEGER NOT NULL,
                details_json TEXT NOT NULL, created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rsi_active_versions_p4(
                target TEXT PRIMARY KEY, version_id TEXT NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rsi_feedback_p4(
                feedback_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, target TEXT NOT NULL,
                category TEXT NOT NULL, severity TEXT NOT NULL, description TEXT NOT NULL,
                evidence_refs_json TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_rsi_feedback_target_p4
                ON rsi_feedback_p4(target,status,created_at);
            """)

    def register_artifact(self, version_id: str, target: str, artifact_type: str,
                          payload: Mapping[str, Any], *, parent_version: str | None = None) -> dict:
        _valid_id(version_id, "version_id")
        _valid_id(target, "target")
        if artifact_type not in _ALLOWED_ARTIFACT_TYPES:
            raise ValueError("artifact_type 必须是 strategy_spec/workflow_spec/model_adapter_spec")
        if not isinstance(payload, Mapping) or not payload:
            raise ValueError("artifact payload 必须是非空 JSON 对象")
        body = dict(payload)
        _bounded_tree(body)
        forbidden_keys = {"weights", "checkpoint_bytes", "credential", "credentials",
                          "api_key", "password", "secret", "private_key",
                          "source_code", "executable_code", "shell_command", "script"}
        def inspect_keys(node):
            if isinstance(node, dict):
                bad = forbidden_keys.intersection(k.casefold() for k in node)
                if bad:
                    raise ValueError("P4 不接收代码、模型权重或凭据字段：" + ", ".join(sorted(bad)))
                for child in node.values():
                    inspect_keys(child)
            elif isinstance(node, list):
                for child in node:
                    inspect_keys(child)
        inspect_keys(body)
        parent = _valid_id(parent_version, "parent_version") if parent_version else None
        encoded = _json(body)
        digest = _sha(encoded)
        with closing(self.ledger._connect()) as db, db:
            old = db.execute("SELECT * FROM rsi_artifacts_p4 WHERE version_id=?", (version_id,)).fetchone()
            if old:
                if old["payload_sha256"] != digest or old["target"] != target or old["artifact_type"] != artifact_type:
                    raise ValueError("version_id 已存在且内容不同；版本不可覆盖")
                return dict(old)
            if parent:
                parent_row = db.execute("SELECT target FROM rsi_artifacts_p4 WHERE version_id=?", (parent,)).fetchone()
                if parent_row is None or parent_row["target"] != target:
                    raise ValueError("parent_version 不存在或 target 不匹配")
            db.execute(
                "INSERT INTO rsi_artifacts_p4 VALUES(?,?,?,?,?,?,?)",
                (version_id,target,artifact_type,encoded,digest,parent,time.time())
            )
        return self.get_artifact(version_id)

    def get_artifact(self, version_id: str) -> dict:
        with closing(self.ledger._connect()) as db:
            row = db.execute("SELECT * FROM rsi_artifacts_p4 WHERE version_id=?", (version_id,)).fetchone()
        if row is None:
            raise KeyError(version_id)
        result = dict(row)
        result["payload"] = json.loads(result.pop("payload_json"))
        return result

    def activate_baseline(self, target: str, version_id: str) -> dict:
        artifact = self.get_artifact(version_id)
        if artifact["target"] != target:
            raise ValueError("artifact target 不匹配")
        with closing(self.ledger._connect()) as db, db:
            current = db.execute("SELECT version_id FROM rsi_active_versions_p4 WHERE target=?", (target,)).fetchone()
            if current is not None and current["version_id"] != version_id:
                raise ValueError("active version 已存在；只能通过 RSI release/rollback 改变")
            db.execute("INSERT OR IGNORE INTO rsi_active_versions_p4 VALUES(?,?,?)",
                       (target,version_id,time.time()))
        return self.active_version(target)

    def active_version(self, target: str) -> dict | None:
        with closing(self.ledger._connect()) as db:
            row = db.execute("SELECT * FROM rsi_active_versions_p4 WHERE target=?", (target,)).fetchone()
        return dict(row) if row else None

    def create_dataset(self, dataset_id: str, description: str, cases: list[Mapping[str, Any]]) -> dict:
        _valid_id(dataset_id, "dataset_id")
        if not isinstance(description,str) or not description.strip() or len(description)>1000:
            raise ValueError("dataset description 必须为 1–1000 字符")
        if not isinstance(cases,list) or len(cases)<3 or len(cases)>1000:
            raise ValueError("评估数据集必须包含 3–1000 个样本")
        normalized=[]
        seen=set()
        for i,case in enumerate(cases):
            if not isinstance(case,Mapping) or "input" not in case:
                raise ValueError(f"第 {i+1} 个样本必须是对象且包含 input")
            item=dict(case)
            case_id=item.get("case_id",f"case_{i+1:04d}")
            _valid_id(case_id,"case_id")
            if case_id in seen:
                raise ValueError("case_id 不能重复")
            seen.add(case_id)
            item["case_id"]=case_id
            _bounded_tree(item)
            normalized.append(item)
        encoded=_json(normalized)
        digest=_sha(encoded)
        with closing(self.ledger._connect()) as db, db:
            old=db.execute("SELECT * FROM rsi_datasets_p4 WHERE dataset_id=?",(dataset_id,)).fetchone()
            if old:
                if old["cases_sha256"] != digest:
                    raise ValueError("dataset_id 已存在且内容不同；数据集不可覆盖")
                return dict(old)
            db.execute("INSERT INTO rsi_datasets_p4 VALUES(?,?,?,?,?,?)",
                       (dataset_id,description,encoded,digest,len(normalized),time.time()))
        return self.get_dataset(dataset_id)

    def get_dataset(self,dataset_id:str)->dict:
        with closing(self.ledger._connect()) as db:
            row=db.execute("SELECT * FROM rsi_datasets_p4 WHERE dataset_id=?",(dataset_id,)).fetchone()
        if row is None: raise KeyError(dataset_id)
        item=dict(row); item["cases"]=json.loads(item.pop("cases_json")); return item

    def record_evaluation(self, result: dict) -> str:
        run_id=uuid.uuid4().hex
        with closing(self.ledger._connect()) as db, db:
            db.execute("""INSERT INTO rsi_evaluation_runs_p4 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id,result["proposal_id"],result["dataset_id"],result["dataset_sha256"],
                 result["baseline_version"],result["candidate_version"],result["evaluator_id"],
                 result["baseline_score"],result["candidate_score"],result["gain"],
                 result["sample_count"],_json(result["regression_metrics"]),int(result["passed"]),
                 _json(result["details"]),time.time()))
        return run_id

    def evaluation_history(self, target: str, limit: int = 30) -> list[dict]:
        if type(limit) is not int or not 1<=limit<=200: raise ValueError("limit 必须为 1–200")
        with closing(self.ledger._connect()) as db:
            rows=db.execute("""SELECT e.* FROM rsi_evaluation_runs_p4 e
                JOIN rsi_proposals_v1 p ON p.proposal_id=e.proposal_id
                WHERE p.target=? ORDER BY e.created_at DESC LIMIT ?""",(target,limit)).fetchall()
        out=[]
        for row in rows:
            item=dict(row); item["regression_metrics"]=json.loads(item.pop("regression_json"))
            item["details"]=json.loads(item.pop("details_json")); out.append(item)
        return out

    def add_feedback(self, project_id: str, target: str, category: str,
                     severity: str, description: str, evidence_refs: list[str] | None = None) -> str:
        _valid_id(project_id,"project_id"); _valid_id(target,"target")
        if category not in {"quality","reliability","latency","cost","safety","usability","other"}:
            raise ValueError("feedback category 无效")
        if severity not in {"low","medium","high","critical"}:
            raise ValueError("severity 无效")
        if not isinstance(description,str) or not description.strip() or len(description)>3000:
            raise ValueError("description 必须为 1–3000 字符")
        refs=evidence_refs or []
        if not isinstance(refs,list) or len(refs)>30 or any(not isinstance(x,str) or len(x)>300 for x in refs):
            raise ValueError("evidence_refs 格式无效")
        fid=uuid.uuid4().hex
        with closing(self.ledger._connect()) as db, db:
            db.execute("INSERT INTO rsi_feedback_p4 VALUES(?,?,?,?,?,?,?,?,?)",
                       (fid,project_id,target,category,severity,description,_json(refs),"open",time.time()))
        return fid

    def feedback_summary(self,target:str)->dict:
        with closing(self.ledger._connect()) as db:
            rows=db.execute("SELECT category,severity,COUNT(*) n FROM rsi_feedback_p4 "
                            "WHERE target=? AND status='open' GROUP BY category,severity ORDER BY category,severity",
                            (target,)).fetchall()
        return {"target":target,"open_feedback":[dict(r) for r in rows]}

    def open_feedback(self, target: str, limit: int = 50) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit 必须为 1–200")
        with closing(self.ledger._connect()) as db:
            rows = db.execute(
                "SELECT * FROM rsi_feedback_p4 WHERE target=? AND status='open' "
                "ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
                "WHEN 'medium' THEN 2 ELSE 3 END, created_at LIMIT ?",
                (target, limit),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["evidence_refs"] = json.loads(item.pop("evidence_refs_json"))
            result.append(item)
        return result

class RSIExperimentEngine:
    """Runs paired, sample-level evaluation and a human-governed release/rollback lifecycle."""
    def __init__(self, ledger, *, orchestrator: RSIOrchestrator | None = None, minimum_samples: int = 3):
        if type(minimum_samples) is not int or minimum_samples<3:
            raise ValueError("minimum_samples 至少为 3")
        self.ledger=ledger
        self.store=EvolutionStore(ledger)
        self.orchestrator=orchestrator or RSIOrchestrator(ledger)
        self.minimum_samples=minimum_samples

    def create_proposal(self, *, proposal_id: str, level: str, target: str,
                        baseline_version: str, candidate_version: str,
                        change_summary: str, dataset_id: str, risk: str="medium") -> dict:
        if level not in _ALLOWED_LEVELS: raise ValueError("level 必须为 L1/L2/L3")
        base=self.store.get_artifact(baseline_version)
        candidate=self.store.get_artifact(candidate_version)
        dataset=self.store.get_dataset(dataset_id)
        if base["target"]!=target or candidate["target"]!=target:
            raise ValueError("候选与基线的 target 必须一致")
        if base["artifact_type"]!=candidate["artifact_type"]:
            raise ValueError("候选与基线 artifact_type 必须一致")
        expected_type = {"L1": "strategy_spec", "L2": "workflow_spec", "L3": "model_adapter_spec"}[level]
        if base["artifact_type"] != expected_type:
            raise ValueError(f"{level} 必须使用 {expected_type}")
        active=self.store.active_version(target)
        if active is None or active["version_id"]!=baseline_version:
            raise ValueError("baseline_version 必须是当前 active version")
        if candidate["parent_version"] != baseline_version:
            raise ValueError("candidate 必须显式声明当前 baseline 为 parent_version")
        proposal=RSIProposal(proposal_id,level,target,baseline_version,candidate_version,
                             change_summary,dataset_id,risk)
        return self.orchestrator.propose(proposal)

    @staticmethod
    def _sample_result(value: Mapping[str,Any], case_id: str) -> tuple[float,dict[str,float]]:
        if not isinstance(value,Mapping) or "score" not in value:
            raise ValueError(f"评估器对 {case_id} 必须返回 score")
        score=value["score"]
        if isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score) or not 0<=score<=1:
            raise ValueError(f"{case_id} score 必须是 0–1 有限数值")
        metrics=value.get("regression_metrics",{})
        if not isinstance(metrics,Mapping): raise ValueError("regression_metrics 必须是映射")
        clean={}
        for key,v in metrics.items():
            if not isinstance(key,str) or isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1:
                raise ValueError("回归指标必须为 0–1 有限数值")
            clean[key]=float(v)
        return float(score),clean

    def evaluate(self, proposal_id: str, evaluator: CaseEvaluator) -> dict:
        proposal=self.orchestrator.get(proposal_id)
        if proposal["state"]!="proposed": raise ValueError("只有 proposed 候选可以评估")
        if not callable(getattr(evaluator,"evaluate_case",None)):
            raise TypeError("evaluator 必须实现 evaluate_case(artifact, case)")
        base=self.store.get_artifact(proposal["baseline_version"])
        cand=self.store.get_artifact(proposal["candidate_version"])
        dataset=self.store.get_dataset(proposal["dataset_id"])
        if dataset["sample_count"]<self.minimum_samples:
            raise ValueError("评估样本不足")
        if _sha(_json(dataset["cases"]))!=dataset["cases_sha256"]:
            raise RuntimeError("评估数据集指纹校验失败")
        details=[]
        baseline_scores=[]; candidate_scores=[]
        all_metrics:dict[str,list[float]]={}
        for case in dataset["cases"]:
            # Give the evaluator isolated copies; a buggy adapter cannot mutate the
            # stored artifact or the sealed dataset while iterating samples.
            base_input = json.loads(_json(base["payload"]))
            candidate_input = json.loads(_json(cand["payload"]))
            case_input = json.loads(_json(case))
            bscore,bmetrics=self._sample_result(
                evaluator.evaluate_case(base_input,case_input),case["case_id"]+" baseline")
            candidate_case = json.loads(_json(case))
            cscore,cmetrics=self._sample_result(
                evaluator.evaluate_case(candidate_input,candidate_case),case["case_id"]+" candidate")
            baseline_scores.append(bscore); candidate_scores.append(cscore)
            for key,value in cmetrics.items(): all_metrics.setdefault(key,[]).append(value)
            details.append({"case_id":case["case_id"],"baseline_score":bscore,
                            "candidate_score":cscore,"gain":cscore-bscore,
                            "candidate_regression_metrics":cmetrics})
        # Worst-case regression prevents an average from hiding a severe sample regression.
        regression={key:max(values) for key,values in all_metrics.items()}
        bmean=sum(baseline_scores)/len(baseline_scores)
        cmean=sum(candidate_scores)/len(candidate_scores)
        eval_result=EvaluationResult(proposal_id,bmean,cmean,regression,len(details),
                                     str(getattr(evaluator,"evaluator_id","external_evaluator")))
        lifecycle=self.orchestrator.evaluate(eval_result)
        record={
            "proposal_id":proposal_id,"dataset_id":dataset["dataset_id"],
            "dataset_sha256":dataset["cases_sha256"],
            "baseline_version":base["version_id"],"candidate_version":cand["version_id"],
            "evaluator_id":eval_result.evaluator_id,"baseline_score":bmean,
            "candidate_score":cmean,"gain":cmean-bmean,"sample_count":len(details),
            "regression_metrics":regression,"passed":lifecycle["state"]=="evaluated",
            "details":details,
        }
        run_id=self.store.record_evaluation(record)
        self.ledger.event("rsi.p4.experiment_completed",actor=eval_result.evaluator_id,
                          payload={"proposal_id":proposal_id,"run_id":run_id,
                                   "gain":record["gain"],"passed":record["passed"],
                                   "sample_count":len(details)})
        return {"lifecycle":lifecycle,"evaluation":record,"run_id":run_id}

    def approve(self, proposal_id: str, *, confirmation: str, actor: str="user") -> dict:
        return self.orchestrator.approve(proposal_id,confirmation=confirmation,actor=actor)

    def release(self, proposal_id: str, *, confirmation: str, actor: str="user") -> dict:
        item=self.orchestrator.get(proposal_id)
        if item["state"]!="approved": raise ValueError("必须先批准候选")
        # The active pointer changes only after the existing lifecycle release succeeds.
        released=self.orchestrator.release(proposal_id,confirmation=confirmation,actor=actor)
        with closing(self.ledger._connect()) as db, db:
            db.execute("INSERT INTO rsi_active_versions_p4 VALUES(?,?,?) "
                       "ON CONFLICT(target) DO UPDATE SET version_id=excluded.version_id,updated_at=excluded.updated_at",
                       (item["target"],item["candidate_version"],time.time()))
        self.ledger.event("rsi.p4.active_version_changed",actor=actor,
                          payload={"target":item["target"],"from":item["baseline_version"],
                                   "to":item["candidate_version"],"proposal_id":proposal_id})
        return released

    def rollback(self, proposal_id: str, *, confirmation: str, actor: str="user") -> dict:
        item=self.orchestrator.get(proposal_id)
        if item["state"]!="released": raise ValueError("只有已发布候选可以回滚")
        active=self.store.active_version(item["target"])
        if active is None or active["version_id"]!=item["candidate_version"]:
            raise RuntimeError("当前 active version 已变化，拒绝覆盖其他版本")
        rolled=self.orchestrator.rollback(proposal_id,confirmation=confirmation,actor=actor)
        with closing(self.ledger._connect()) as db, db:
            db.execute("UPDATE rsi_active_versions_p4 SET version_id=?,updated_at=? WHERE target=?",
                       (item["baseline_version"],time.time(),item["target"]))
        self.ledger.event("rsi.p4.active_version_rolled_back",actor=actor,
                          payload={"target":item["target"],"from":item["candidate_version"],
                                   "to":item["baseline_version"],"proposal_id":proposal_id})
        return rolled

    def diagnose_and_propose(self, *, target: str, dataset_id: str,
                             diagnoser: Callable[[dict], Mapping[str, Any]],
                             level: str = "L1", risk: str = "medium") -> dict:
        """Turn recorded feedback into a bounded candidate spec via an injected critic."""
        if not callable(diagnoser):
            raise TypeError("diagnoser 必须是可调用函数")
        if level not in _ALLOWED_LEVELS:
            raise ValueError("level 必须为 L1/L2/L3")
        if risk not in {"low", "medium", "high", "critical"}:
            raise ValueError("risk 无效")
        active = self.store.active_version(target)
        if active is None:
            raise ValueError("目标尚无 active baseline")
        baseline = self.store.get_artifact(active["version_id"])
        feedback = self.store.open_feedback(target, limit=50)
        if not feedback:
            raise ValueError("没有可用于诊断的开放反馈")
        dataset = self.store.get_dataset(dataset_id)
        request = {
            "target": target,
            "baseline_version": baseline["version_id"],
            "artifact_type": baseline["artifact_type"],
            "baseline_payload": baseline["payload"],
            "feedback": feedback,
            "evaluation_dataset": {
                "dataset_id": dataset["dataset_id"],
                "sample_count": dataset["sample_count"],
                "sha256": dataset["cases_sha256"],
                "description": dataset["description"],
            },
            "constraints": {
                "must_not_write_source_code": True,
                "must_not_deploy_model_weights": True,
                "must_not_change_active_version": True,
                "candidate_must_be_json": True,
                "evaluation_required_before_approval": True,
            },
        }
        diagnosis = diagnoser(request)
        required = {"problem_statement", "change_summary", "candidate_payload", "next_test"}
        if not isinstance(diagnosis, Mapping) or not required.issubset(diagnosis):
            raise ValueError("诊断器输出缺少必需字段")
        for key in ("problem_statement", "change_summary", "next_test"):
            value = diagnosis[key]
            if not isinstance(value, str) or not value.strip() or len(value) > 3000:
                raise ValueError(f"诊断字段 {key} 无效")
        candidate_payload = diagnosis["candidate_payload"]
        if not isinstance(candidate_payload, Mapping) or not candidate_payload:
            raise ValueError("candidate_payload 必须为非空 JSON 对象")
        candidate_version = "candidate_" + uuid.uuid4().hex
        self.store.register_artifact(candidate_version, target, baseline["artifact_type"],
                                     candidate_payload, parent_version=baseline["version_id"])
        proposal_id = "proposal_" + uuid.uuid4().hex
        proposal = self.create_proposal(
            proposal_id=proposal_id, level=level, target=target,
            baseline_version=baseline["version_id"], candidate_version=candidate_version,
            change_summary=diagnosis["change_summary"], dataset_id=dataset_id, risk=risk,
        )
        self.ledger.event("rsi.p4.diagnosis_created", actor="diagnoser",
                          payload={"proposal_id": proposal_id, "target": target,
                                   "problem_statement": diagnosis["problem_statement"],
                                   "next_test": diagnosis["next_test"],
                                   "feedback_count": len(feedback)})
        return {
            "diagnosis": {"problem_statement": diagnosis["problem_statement"],
                          "change_summary": diagnosis["change_summary"],
                          "next_test": diagnosis["next_test"],
                          "feedback_count": len(feedback)},
            "candidate_version": candidate_version,
            "proposal": proposal,
            "state": "proposed",
            "next_required_action": "独立评估候选；通过后仍需人工批准与发布",
        }

    def compare_versions(self,target:str,limit:int=30)->dict:
        active=self.store.active_version(target)
        return {"target":target,"active_version":active,
                "history":self.store.evaluation_history(target,limit),
                "feedback":self.store.feedback_summary(target)}
