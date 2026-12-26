"""Minimal governed execution kernel for GrowthMentor."""
from app.core.paths import get_data_dir

import argparse
import json
import uuid
from contextlib import closing

from app.core.sqlite_utils import LegacyLedger
from app.superagent.registry import (
    ROOT,
    load_projects,
    project_status,
)

DB = get_data_dir(root=ROOT) / "superagent_engine.db"
POLICY_VERSION = 1


class GovernanceEngine(LegacyLedger):
    def __init__(self, db_path=DB):
        super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    capability TEXT NOT NULL,
                    source TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY,
                    decision_id INTEGER NOT NULL,
                    project_id TEXT NOT NULL,
                    capability TEXT NOT NULL,
                    mandate_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    result_json TEXT,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS ticket_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def _project(self, project_id):
        for project in load_projects():
            if project["id"] == project_id:
                return project
        raise ValueError(f"未注册项目：{project_id}")

    @staticmethod
    def _event(db, ticket_id, event, detail=""):
        db.execute(
            "INSERT INTO ticket_events "
            "(ticket_id,event,detail) VALUES (?,?,?)",
            (ticket_id, event, detail),
        )

    def request(self, project_id, capability, *, explicit=False):
        """Gate: only explicitly requested read-only work is admitted."""
        self._project(project_id)

        if type(explicit) is not bool:
            raise ValueError("explicit must be boolean")

        source = "local_operator" if explicit else "unrequested"

        if capability != "project.inspect":
            outcome = "denied"
            reason = "该能力尚未获得执行授权"
        elif not explicit:
            outcome = "observed"
            reason = "主动建议默认仅记录，不执行"
        else:
            outcome = "accepted"
            reason = "本地用户明确发起只读检查"

        with closing(self._connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO decisions "
                "(project_id,capability,source,outcome,reason) "
                "VALUES (?,?,?,?,?)",
                (project_id, capability, source, outcome, reason),
            )
            decision_id = cursor.lastrowid
            ticket_id = None

            if outcome == "accepted":
                ticket_id = uuid.uuid4().hex
                mandate = {
                    "project_id": project_id,
                    "capability": capability,
                    "source": source,
                    "policy_version": POLICY_VERSION,
                    "read_only": True,
                    "executor": "project_registry_inspector",
                }
                db.execute(
                    "INSERT INTO tickets "
                    "(id,decision_id,project_id,capability,"
                    "mandate_json,state) "
                    "VALUES (?,?,?,?,?,?)",
                    (
                        ticket_id,
                        decision_id,
                        project_id,
                        capability,
                        json.dumps(mandate),
                        "queued",
                    ),
                )
                self._event(db, ticket_id, "accepted", reason)

        return {
            "decision_id": decision_id,
            "outcome": outcome,
            "reason": reason,
            "ticket_id": ticket_id,
        }

    def get_ticket(self, ticket_id):
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM tickets WHERE id=?",
                (ticket_id,),
            ).fetchone()

        if row is None:
            raise ValueError("工单不存在")

        data = dict(row)
        data["mandate"] = json.loads(
            data.pop("mandate_json")
        )
        raw = data.pop("result_json")
        data["result"] = json.loads(raw) if raw else None
        return data

    def run(self, ticket_id):
        """Only the fixed, read-only inspector can execute."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM tickets WHERE id=?",
                (ticket_id,),
            ).fetchone()

            if row is None or row["state"] != "queued":
                raise ValueError("工单不存在或状态不允许执行")

            mandate = json.loads(row["mandate_json"])

            if (
                mandate.get("capability") != "project.inspect"
                or mandate.get("read_only") is not True
                or mandate.get("executor")
                    != "project_registry_inspector"
                or mandate.get("policy_version") != POLICY_VERSION
            ):
                raise PermissionError("工单授权范围无效")

            project_id = row["project_id"]
            self._project(project_id)

            db.execute(
                "UPDATE tickets SET state='running',"
                "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (ticket_id,),
            )
            self._event(
                db, ticket_id, "assigned",
                "project_registry_inspector",
            )

        try:
            # Fixed read-only operation; no arbitrary shell commands.
            result = project_status(self._project(project_id))
        except Exception as exc:
            with closing(self._connect()) as db, db:
                db.execute(
                    "UPDATE tickets SET state='failed',"
                    "result_json=?,updated_at=CURRENT_TIMESTAMP "
                    "WHERE id=?",
                    (
                        json.dumps({
                            "error": type(exc).__name__,
                            "message": str(exc)[:300],
                        }),
                        ticket_id,
                    ),
                )
                self._event(db, ticket_id, "failed", str(exc)[:300])
            raise

        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE tickets SET state='ready',"
                "result_json=?,updated_at=CURRENT_TIMESTAMP "
                "WHERE id=? AND state='running'",
                (json.dumps(result, ensure_ascii=False), ticket_id),
            )
            self._event(db, ticket_id, "ready", "只读检查完成")

        return self.get_ticket(ticket_id)

    def recover(self, ticket_id):
        """Explicit recovery is safe only for idempotent inspection."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state,capability FROM tickets WHERE id=?",
                (ticket_id,),
            ).fetchone()

            if (
                row is None
                or row["state"] != "running"
                or row["capability"] != "project.inspect"
            ):
                raise ValueError("不允许自动恢复此工单")

            db.execute(
                "UPDATE tickets SET state='queued',"
                "updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (ticket_id,),
            )
            self._event(
                db, ticket_id, "recovered",
                "人工请求恢复可重复执行的只读任务",
            )

        return self.get_ticket(ticket_id)

    def overview(self):
        with closing(self._connect()) as db:
            tickets = [
                dict(row) for row in db.execute(
                    "SELECT id,project_id,capability,state,"
                    "updated_at FROM tickets "
                    "ORDER BY updated_at DESC,id DESC LIMIT 30"
                )
            ]
            decisions = [
                dict(row) for row in db.execute(
                    "SELECT id,project_id,capability,outcome,"
                    "reason FROM decisions ORDER BY id DESC LIMIT 20"
                )
            ]
        return {"tickets": tickets, "decisions": decisions}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["observe", "request", "run", "recover", "status"],
    )
    parser.add_argument("--project", default=None, help="项目注册表中的项目 ID")
    parser.add_argument("--ticket", default="")
    args = parser.parse_args()

    if args.action in ("observe", "request") and not args.project:
        parser.error("observe/request 必须通过 --project 指定已注册项目 ID")

    engine = GovernanceEngine()

    if args.action == "status":
        result = engine.overview()
    elif args.action in ("observe", "request"):
        result = engine.request(
            args.project,
            "project.inspect",
            explicit=(args.action == "request"),
        )
    elif args.action == "run":
        result = engine.run(args.ticket)
    else:
        result = engine.recover(args.ticket)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
