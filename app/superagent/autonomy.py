"""Persistent, scoped read-only autonomy on top of the existing GovernanceEngine.

No daemon, model calls, external writes, or automatic privileged escalation.
"""

import argparse
import json
import sys
import time
import uuid
from contextlib import closing

from app.superagent.governance import GovernanceEngine
from app.superagent.registry import project_status


CAPABILITY = "project.inspect"
MAX_HOURS = 24 * 7


def available_mandate(db, project_id):
    """Check expiry and count outstanding reservations in the caller's transaction."""
    candidates = db.execute(
        "SELECT * FROM autonomy_mandates_v1 "
        "WHERE project_id=? AND capability=? AND status='active' "
        "AND expires_at>? ORDER BY created_at DESC,id DESC",
        (project_id, CAPABILITY, int(time.time())),
    ).fetchall()
    for mandate in candidates:
        reserved = db.execute(
            "SELECT COUNT(*) FROM autonomy_ticket_mandates_v1 b "
            "JOIN tickets t ON t.id=b.ticket_id "
            "WHERE b.mandate_id=? AND t.state IN ('queued','running')",
            (mandate["id"],),
        ).fetchone()[0]
        if mandate["uses"] + reserved < mandate["max_uses"]:
            return mandate
    return None


def queue_inspection(db, project_id, decision_id, mandate_id):
    """Record an accepted read-only ticket and reserve its mandate atomically."""
    ticket_id = uuid.uuid4().hex
    mandate_json = json.dumps({
        "project_id": project_id, "capability": CAPABILITY,
        "read_only": True, "executor": "project_registry_inspector",
        "autonomy_mandate_id": mandate_id, "policy_version": 1,
    })
    db.execute(
        "INSERT INTO tickets (id,decision_id,project_id,capability,mandate_json,state) "
        "VALUES (?,?,?,?,?,'queued')",
        (ticket_id, decision_id, project_id, CAPABILITY, mandate_json),
    )
    db.execute(
        "INSERT INTO autonomy_ticket_mandates_v1 (ticket_id,mandate_id) VALUES (?,?)",
        (ticket_id, mandate_id),
    )
    db.execute("INSERT INTO autonomy_attempts_v1(ticket_id) VALUES (?)", (ticket_id,))
    return ticket_id


class AutonomyEngine(GovernanceEngine):
    def __init__(self, db_path=None):
        if db_path is None:
            super().__init__()
        else:
            super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS autonomy_mandates_v1 (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    capability TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    max_uses INTEGER NOT NULL,
                    uses INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL CHECK(status IN ('active','revoked')),
                    issuer TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS autonomy_mandate_events_v1 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mandate_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS autonomy_ticket_mandates_v1 (
                    ticket_id TEXT PRIMARY KEY,
                    mandate_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS autonomy_attempts_v1 (
                    ticket_id TEXT PRIMARY KEY,
                    attempts INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS autonomy_attention_v1 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    capability TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    ticket_id TEXT,
                    state TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE UNIQUE INDEX IF NOT EXISTS autonomy_attention_open_v1
                ON autonomy_attention_v1(project_id,capability,kind)
                WHERE state='open';
            """)

    @staticmethod
    def _attention(db, project_id, capability, kind, summary, ticket_id=None):
        db.execute(
            "INSERT OR IGNORE INTO autonomy_attention_v1 "
            "(project_id,capability,kind,summary,ticket_id) VALUES (?,?,?,?,?)",
            (project_id, capability, kind, summary, ticket_id),
        )

    def grant(self, project_id, *, hours=24, max_uses=5, issuer="local_operator"):
        """Trusted local-operator entry point; caller authentication is not implemented yet."""
        self._project(project_id)
        if type(hours) is not int or not 1 <= hours <= MAX_HOURS:
            raise ValueError("hours 必须为 1 到 168 的整数")
        if type(max_uses) is not int or not 1 <= max_uses <= 100:
            raise ValueError("max_uses 必须为 1 到 100 的整数")
        if issuer != "local_operator":
            raise PermissionError("当前仅允许本地操作员签发授权")
        mandate_id = uuid.uuid4().hex
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO autonomy_mandates_v1 "
                "(id,project_id,capability,expires_at,max_uses,status,issuer) "
                "VALUES (?,?,?,?,?,'active',?)",
                (mandate_id, project_id, CAPABILITY,
                 int(time.time()) + hours * 3600, max_uses, issuer),
            )
            db.execute(
                "INSERT INTO autonomy_mandate_events_v1(mandate_id,event,detail) "
                "VALUES (?,?,?)",
                (mandate_id, "granted", f"scope={CAPABILITY}, uses={max_uses}, hours={hours}"),
            )
            db.execute(
                "UPDATE autonomy_attention_v1 SET state='resolved' "
                "WHERE project_id=? AND capability=? AND kind='approval_needed' AND state='open'",
                (project_id, CAPABILITY),
            )
        return {"mandate_id": mandate_id, "project_id": project_id,
                "capability": CAPABILITY, "hours": hours, "max_uses": max_uses}

    def revoke(self, mandate_id):
        """Queued work is blocked immediately; already-started read-only work can finish."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id,status FROM autonomy_mandates_v1 WHERE id=?",
                (mandate_id,),
            ).fetchone()
            if row is None:
                raise ValueError("授权不存在")
            db.execute(
                "UPDATE autonomy_mandates_v1 SET status='revoked' WHERE id=?",
                (mandate_id,),
            )
            db.execute(
                "INSERT INTO autonomy_mandate_events_v1(mandate_id,event,detail) "
                "VALUES (?,?,?)", (mandate_id, "revoked", "本地操作员撤销")
            )
            queued = db.execute(
                "SELECT t.id FROM tickets t JOIN autonomy_ticket_mandates_v1 b "
                "ON t.id=b.ticket_id WHERE b.mandate_id=? AND t.state='queued'",
                (mandate_id,),
            ).fetchall()
            for item in queued:
                db.execute("UPDATE tickets SET state='blocked' WHERE id=?", (item["id"],))
                self._event(db, item["id"], "blocked", "授权已被撤销")
        return {"mandate_id": mandate_id, "state": "revoked", "blocked_queued": len(queued)}

    def enqueue(self, project_id, *, origin="proactive"):
        """Authorized proposals create tickets; others are recorded only."""
        self._project(project_id)
        if origin not in ("proactive", "user_request"):
            raise ValueError("无效请求来源")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            selected = available_mandate(db, project_id)
            allowed = selected is not None
            reason = ("有效授权范围内自动准入" if allowed else
                      "未获得有效授权或执行次数已用尽；仅记录")
            cursor = db.execute(
                "INSERT INTO decisions (project_id,capability,source,outcome,reason) "
                "VALUES (?,?,?,?,?)",
                (project_id, CAPABILITY, origin,
                 "accepted" if allowed else "observed", reason),
            )
            if not allowed:
                if origin == "user_request":
                    self._attention(db, project_id, CAPABILITY, "approval_needed",
                                    "需要明确授权，才能自动检查该项目")
                return {"outcome": "observed", "ticket_id": None,
                        "decision_id": cursor.lastrowid, "reason": reason}
            ticket_id = queue_inspection(db, project_id, cursor.lastrowid, selected["id"])
            self._event(db, ticket_id, "accepted", "来自持续授权的自动工单")
        return {"outcome": "accepted", "ticket_id": ticket_id,
                "mandate_id": selected["id"], "reason": reason}

    def run(self, ticket_id):
        """Dispatch authorization and budget consumption are one atomic transaction."""
        denied = None
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT t.*,b.mandate_id,m.project_id AS m_project,"
                "m.capability AS m_capability,m.expires_at,m.max_uses,m.uses,m.status "
                "FROM tickets t LEFT JOIN autonomy_ticket_mandates_v1 b "
                "ON b.ticket_id=t.id LEFT JOIN autonomy_mandates_v1 m "
                "ON m.id=b.mandate_id WHERE t.id=?",
                (ticket_id,),
            ).fetchone()
            if row is None or row["state"] != "queued":
                raise ValueError("工单不存在或不在排队状态")
            metadata = json.loads(row["mandate_json"])
            permitted = (
                row["mandate_id"] is not None
                and row["status"] == "active"
                and row["expires_at"] > int(time.time())
                and row["uses"] < row["max_uses"]
                and row["project_id"] == row["m_project"]
                and row["capability"] == row["m_capability"] == CAPABILITY
                and metadata.get("autonomy_mandate_id") == row["mandate_id"]
                and metadata.get("read_only") is True
                and metadata.get("executor") == "project_registry_inspector"
                and metadata.get("policy_version") == 1
            )
            if not permitted:
                db.execute("UPDATE tickets SET state='blocked' WHERE id=?", (ticket_id,))
                self._event(db, ticket_id, "blocked", "授权无效、已撤销或次数已用尽")
                denied = "工单不在有效授权范围内"
            else:
                db.execute(
                    "UPDATE autonomy_mandates_v1 SET uses=uses+1 WHERE id=?",
                    (row["mandate_id"],),
                )
                db.execute(
                    "UPDATE autonomy_attempts_v1 SET attempts=attempts+1 WHERE ticket_id=?",
                    (ticket_id,),
                )
                db.execute("UPDATE tickets SET state='running' WHERE id=?", (ticket_id,))
                self._event(db, ticket_id, "assigned", "project_registry_inspector")
                project_id = row["project_id"]
        if denied:
            raise PermissionError(denied)
        try:
            result = project_status(self._project(project_id))
            if not result.get("exists"):
                raise FileNotFoundError("项目目录不存在")
        except Exception as exc:
            with closing(self._connect()) as db, db:
                db.execute(
                    "UPDATE tickets SET state='failed',result_json=? WHERE id=? AND state='running'",
                    (json.dumps({"error": type(exc).__name__,
                                 "message": str(exc)[:300]}), ticket_id),
                )
                self._event(db, ticket_id, "failed", type(exc).__name__)
                self._attention(db, project_id, CAPABILITY, "execution_failed",
                                "只读检查失败，需要查看或恢复", ticket_id)
            raise
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE tickets SET state='ready',result_json=? "
                "WHERE id=? AND state='running'",
                (json.dumps(result, ensure_ascii=False), ticket_id),
            )
            self._event(db, ticket_id, "ready", "已完成，只记入历史，不要求审批")
        return self.get_ticket(ticket_id)

    def process(self, limit=10):
        """Foreground batch dispatch. This is NOT a background scheduler."""
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("limit 必须为 1 到 30")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT t.id FROM tickets t JOIN autonomy_ticket_mandates_v1 b "
                "ON b.ticket_id=t.id WHERE t.state='queued' "
                "ORDER BY t.updated_at,t.id LIMIT ?", (limit,),
            ).fetchall()
        outcomes = []
        for row in rows:
            try:
                ticket = self.run(row["id"])
                outcomes.append({"ticket_id": row["id"], "state": ticket["state"]})
            except Exception as exc:
                outcomes.append({"ticket_id": row["id"],
                                 "state": "blocked_or_failed",
                                 "reason": type(exc).__name__})
        return outcomes

    def recover_interrupted(self):
        """Requeue at most once after a crash, only if authority still valid."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT t.id,t.project_id,m.id AS m_id,m.status,m.expires_at,"
                "m.uses,m.max_uses,a.attempts FROM tickets t "
                "JOIN autonomy_ticket_mandates_v1 b ON b.ticket_id=t.id "
                "JOIN autonomy_mandates_v1 m ON m.id=b.mandate_id "
                "JOIN autonomy_attempts_v1 a ON a.ticket_id=t.id "
                "WHERE t.state='running'"
            ).fetchall()
            recovered = 0
            blocked = 0
            for row in rows:
                valid = (row["status"] == "active" and
                         row["expires_at"] > int(time.time()) and
                         row["uses"] < row["max_uses"] and
                         row["attempts"] < 2)
                if valid:
                    db.execute("UPDATE tickets SET state='queued' WHERE id=?", (row["id"],))
                    self._event(db, row["id"], "recovered", "只读任务恢复一次")
                    recovered += 1
                else:
                    db.execute("UPDATE tickets SET state='blocked' WHERE id=?", (row["id"],))
                    self._event(db, row["id"], "blocked", "恢复条件不满足")
                    self._attention(db, row["project_id"], CAPABILITY,
                                    "recovery_needed", "自动恢复条件不满足", row["id"])
                    blocked += 1
        return {"recovered": recovered, "blocked": blocked}

    def resolve_attention(self, attention_id):
        if type(attention_id) is not int or attention_id < 1:
            raise ValueError("attention_id 必须为正整数")
        with closing(self._connect()) as db, db:
            changed = db.execute(
                "UPDATE autonomy_attention_v1 SET state='resolved' "
                "WHERE id=? AND state='open'", (attention_id,)
            ).rowcount
        return {"attention_id": attention_id, "resolved": changed == 1}

    def dashboard(self):
        with closing(self._connect()) as db:
            mandates = [dict(x) for x in db.execute(
                "SELECT id,project_id,capability,expires_at,max_uses,uses,status "
                "FROM autonomy_mandates_v1 ORDER BY created_at DESC LIMIT 30")]
            attention = [dict(x) for x in db.execute(
                "SELECT id,project_id,kind,summary,ticket_id FROM autonomy_attention_v1 "
                "WHERE state='open' ORDER BY id DESC LIMIT 20")]
            events = [dict(x) for x in db.execute(
                "SELECT mandate_id,event,detail,created_at "
                "FROM autonomy_mandate_events_v1 ORDER BY id DESC LIMIT 20")]
        return {"attention_required": attention,
                "mandates": mandates, "mandate_events": events,
                "work": self.overview()}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    grant = sub.add_parser("grant")
    grant.add_argument("--project", required=True)
    grant.add_argument("--hours", type=int, default=24)
    grant.add_argument("--max-uses", type=int, default=5)
    revoke = sub.add_parser("revoke")
    revoke.add_argument("--mandate", required=True)
    for name in ("enqueue", "observe", "inspect"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--project", required=True)
    process = sub.add_parser("process")
    process.add_argument("--limit", type=int, default=10)
    sub.add_parser("recover")
    ack = sub.add_parser("ack")
    ack.add_argument("--attention", type=int, required=True)
    sub.add_parser("status")
    args = parser.parse_args()
    engine = AutonomyEngine()
    if args.action == "grant":
        if not sys.stdin.isatty():
            raise SystemExit("只能在交互式操作员终端授权")
        phrase = f"AUTHORIZE {args.project} {args.max_uses} {args.hours}"
        print("授权只允许 project.inspect，不授予项目修改权限。")
        if input(f"确认请输入 {phrase}: ").strip() != phrase:
            raise SystemExit("授权已取消")
        result = engine.grant(args.project, hours=args.hours, max_uses=args.max_uses)
    elif args.action == "revoke":
        if not sys.stdin.isatty() or input("输入 REVOKE 确认撤销授权: ").strip() != "REVOKE":
            raise SystemExit("未撤销")
        result = engine.revoke(args.mandate)
    elif args.action in ("enqueue", "observe", "inspect"):
        result = engine.enqueue(args.project, origin=("user_request" if args.action == "inspect" else "proactive"))
        if args.action == "inspect" and result.get("ticket_id"):
            result["execution"] = engine.run(result["ticket_id"])["state"]
    elif args.action == "process":
        result = engine.process(args.limit)
    elif args.action == "recover":
        result = engine.recover_interrupted()
    elif args.action == "ack":
        result = engine.resolve_attention(args.attention)
    else:
        result = engine.dashboard()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
