from __future__ import annotations
import json, time, uuid
from contextlib import closing
from dataclasses import asdict
from .contracts import RSIProposal, EvaluationResult
from .policy import GovernancePolicy

_ALLOWED = {
    "proposed": {"evaluated", "rejected"},
    "evaluated": {"approved", "rejected"},
    "approved": {"released", "rejected"},
    "released": {"rolled_back"},
    "rejected": set(),
    "rolled_back": set(),
}

class RSIOrchestrator:
    """Governed candidate lifecycle. It evaluates evidence; it never edits code or weights."""
    def __init__(self, ledger, policy: GovernancePolicy | None = None):
        self.ledger = ledger
        self.policy = policy or GovernancePolicy()
        self.ledger.initialize()

    def propose(self, proposal: RSIProposal) -> dict:
        now = time.time()
        with closing(self.ledger._connect()) as db, db:
            db.execute("""INSERT INTO rsi_proposals_v1
                (proposal_id,level,target,baseline_version,candidate_version,change_summary,
                 dataset_id,risk,state,created_at,updated_at)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (proposal.proposal_id, proposal.level, proposal.target,
                 proposal.baseline_version, proposal.candidate_version,
                 proposal.change_summary, proposal.evaluation_dataset_id,
                 proposal.risk, "proposed", now, now))
            self._transition(db, proposal.proposal_id, "", "proposed", "system", "candidate created")
        self.ledger.event("rsi.proposed", actor="system", payload=asdict(proposal))
        return self.get(proposal.proposal_id)

    def evaluate(self, result: EvaluationResult) -> dict:
        current = self.get(result.proposal_id)
        if current["state"] != "proposed":
            raise ValueError("只有 proposed 状态的候选可以评估")
        proposal = current
        if result.sample_count < 3:
            raise ValueError("独立评估样本至少为 3")
        gain = result.candidate_score - result.baseline_score
        severe = [k for k,v in result.regression_metrics.items()
                  if v > self.policy.maximum_regression]
        passed = gain >= self.policy.minimum_gain and not severe
        payload = {
            "baseline_score": result.baseline_score,
            "candidate_score": result.candidate_score,
            "gain": gain, "regression_metrics": dict(result.regression_metrics),
            "sample_count": result.sample_count, "evaluator_id": result.evaluator_id,
            "passed": passed, "regression_failures": severe,
        }
        state = "evaluated" if passed else "rejected"
        with closing(self.ledger._connect()) as db, db:
            db.execute("UPDATE rsi_proposals_v1 SET state=?,evaluation_json=?,updated_at=? WHERE proposal_id=?",
                       (state, json.dumps(payload, ensure_ascii=False), time.time(), result.proposal_id))
            self._transition(db, result.proposal_id, "proposed", state,
                             result.evaluator_id, "evaluation passed" if passed else "evaluation failed")
        self.ledger.event("rsi.evaluated", actor=result.evaluator_id,
                          payload={"proposal_id": result.proposal_id, **payload})
        return self.get(result.proposal_id)

    def approve(self, proposal_id: str, *, confirmation: str, actor: str = "user") -> dict:
        item = self.get(proposal_id)
        expected = f"APPROVE {proposal_id}"
        if confirmation != expected:
            raise PermissionError("批准候选必须输入完整确认语句")
        if item["state"] != "evaluated":
            raise ValueError("只有通过评估的候选可以批准")
        with closing(self.ledger._connect()) as db, db:
            db.execute("UPDATE rsi_proposals_v1 SET state='approved',updated_at=? WHERE proposal_id=?",
                       (time.time(), proposal_id))
            self._transition(db, proposal_id, "evaluated", "approved", actor, "human approval")
        return self.get(proposal_id)

    def release(self, proposal_id: str, *, confirmation: str, actor: str = "user") -> dict:
        item = self.get(proposal_id)
        if item["state"] != "approved":
            raise ValueError("候选必须先通过评估并获得批准")
        allowed, reason = self.policy.authorize("publish_strategy_overlay",
                                                  explicit_user_approval=(confirmation == f"RELEASE {proposal_id}"),
                                                  risk=item["risk"])
        if not allowed:
            raise PermissionError(reason)
        with closing(self.ledger._connect()) as db, db:
            db.execute("UPDATE rsi_proposals_v1 SET state='released',updated_at=? WHERE proposal_id=?",
                       (time.time(), proposal_id))
            self._transition(db, proposal_id, "approved", "released", actor, "approved release")
        self.ledger.event("rsi.released", actor=actor, payload={"proposal_id": proposal_id})
        return self.get(proposal_id)

    def rollback(self, proposal_id: str, *, confirmation: str, actor: str = "user") -> dict:
        if confirmation != f"ROLLBACK {proposal_id}":
            raise PermissionError("回滚必须输入完整确认语句")
        item = self.get(proposal_id)
        if item["state"] != "released":
            raise ValueError("只有 released 状态可以回滚")
        with closing(self.ledger._connect()) as db, db:
            db.execute("UPDATE rsi_proposals_v1 SET state='rolled_back',updated_at=? WHERE proposal_id=?",
                       (time.time(), proposal_id))
            self._transition(db, proposal_id, "released", "rolled_back", actor, "user requested rollback")
        self.ledger.event("rsi.rolled_back", actor=actor, payload={"proposal_id": proposal_id})
        return self.get(proposal_id)

    def reject(self, proposal_id: str, *, reason: str, actor: str = "user") -> dict:
        item = self.get(proposal_id)
        if item["state"] not in {"proposed", "evaluated", "approved"}:
            raise ValueError("当前状态不能拒绝")
        with closing(self.ledger._connect()) as db, db:
            db.execute("UPDATE rsi_proposals_v1 SET state='rejected',updated_at=? WHERE proposal_id=?",
                       (time.time(), proposal_id))
            self._transition(db, proposal_id, item["state"], "rejected", actor, reason[:1000])
        return self.get(proposal_id)

    def get(self, proposal_id: str) -> dict:
        with closing(self.ledger._connect()) as db:
            row = db.execute("SELECT * FROM rsi_proposals_v1 WHERE proposal_id=?",
                             (proposal_id,)).fetchone()
        if row is None:
            raise KeyError(proposal_id)
        item = dict(row)
        item["evaluation"] = json.loads(item.pop("evaluation_json"))
        return item

    @staticmethod
    def _transition(db, proposal_id, old, new, actor, reason):
        if old and new not in _ALLOWED.get(old, set()):
            raise ValueError(f"非法 RSI 状态迁移：{old} -> {new}")
        db.execute("INSERT INTO rsi_transitions_v1 VALUES(?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, proposal_id, old, new, actor, reason, time.time()))
