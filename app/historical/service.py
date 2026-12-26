"""SQLite-backed historical mentor library, matching, and strategy adoption."""
from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from app.historical.matcher import rank_people, tokens
from app.historical.schema import validate_dataset

from app.core.value_codec import canonical_json as _json, sha256_json as _sha
from app.core.sqlite_utils import LazySQLiteStore, connect_sqlite_readonly


class HistoricalMentorStore(LazySQLiteStore):
    def ensure_schema(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS historical_people_v1 (
                    person_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    era TEXT NOT NULL,
                    domains_json TEXT NOT NULL,
                    overview TEXT NOT NULL,
                    limitations_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS historical_sources_v1 (
                    source_id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    publisher TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    locator TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(person_id) REFERENCES historical_people_v1(person_id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS historical_claims_v1 (
                    claim_id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    period TEXT NOT NULL DEFAULT '',
                    context TEXT NOT NULL,
                    actions_json TEXT NOT NULL,
                    outcomes_json TEXT NOT NULL,
                    strategies_json TEXT NOT NULL,
                    constraints_json TEXT NOT NULL,
                    source_ids_json TEXT NOT NULL,
                    evidence_level TEXT NOT NULL,
                    FOREIGN KEY(person_id) REFERENCES historical_people_v1(person_id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS historical_matches_v1 (
                    match_id TEXT PRIMARY KEY,
                    profile_json TEXT NOT NULL,
                    profile_sha256 TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS historical_source_chunks_v1 (
                    chunk_id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    char_start INTEGER NOT NULL,
                    char_end INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(person_id) REFERENCES historical_people_v1(person_id) ON DELETE CASCADE,
                    FOREIGN KEY(source_id) REFERENCES historical_sources_v1(source_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS historical_chunks_source_v1
                    ON historical_source_chunks_v1(person_id, source_id, chunk_index);
                CREATE TABLE IF NOT EXISTS historical_adoptions_v1 (
                    adoption_id TEXT PRIMARY KEY,
                    match_id TEXT NOT NULL,
                    person_id TEXT NOT NULL,
                    claim_id TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    user_note TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS historical_sources_person_v1 ON historical_sources_v1(person_id);
                CREATE INDEX IF NOT EXISTS historical_claims_person_v1 ON historical_claims_v1(person_id);
                CREATE INDEX IF NOT EXISTS historical_adoptions_active_v1 ON historical_adoptions_v1(active, created_at);
            """)

    def import_people(self, payload: Any, *, overwrite: bool = False) -> dict[str, Any]:
        people = validate_dataset(payload)
        self.ensure_schema()
        imported = []
        with closing(self.connect()) as db, db:
            for person in people:
                exists = db.execute("SELECT 1 FROM historical_people_v1 WHERE person_id=?", (person["person_id"],)).fetchone()
                if exists and not overwrite:
                    raise ValueError(f"人物已存在：{person['person_id']}；如需更新请显式设置 overwrite=True")
                if exists:
                    db.execute("DELETE FROM historical_adoptions_v1 WHERE person_id=?", (person["person_id"],))
                    db.execute("DELETE FROM historical_people_v1 WHERE person_id=?", (person["person_id"],))
                db.execute(
                    "INSERT INTO historical_people_v1(person_id,name,era,domains_json,overview,limitations_json) VALUES(?,?,?,?,?,?)",
                    (person["person_id"], person["name"], person["era"], _json(person["domains"]),
                     person["overview"], _json(person["limitations"])),
                )
                for source in person["sources"]:
                    db.execute(
                        "INSERT INTO historical_sources_v1(source_id,person_id,title,publisher,url,source_type,verification_status,locator,notes)"
                        " VALUES(?,?,?,?,?,?,?,?,?)",
                        (source["source_id"], person["person_id"], source["title"], source["publisher"],
                         source["url"], source["source_type"], source["verification_status"],
                         source["locator"], source["notes"]),
                    )
                for claim in person["trajectory"]:
                    db.execute(
                        "INSERT INTO historical_claims_v1(claim_id,person_id,stage,period,context,actions_json,outcomes_json,strategies_json,"
                        "constraints_json,source_ids_json,evidence_level) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (claim["claim_id"], person["person_id"], claim["stage"], claim["period"], claim["context"],
                         _json(claim["actions"]), _json(claim["outcomes"]), _json(claim["strategies"]),
                         _json(claim["constraints"]), _json(claim["source_ids"]), claim["evidence_level"]),
                    )
                imported.append(person["person_id"])
        return {"imported": imported, "count": len(imported), "overwrite": overwrite}

    def list_people(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        with closing(self.connect_readonly()) as db:
            rows = db.execute("SELECT person_id,name,era,domains_json,overview,updated_at FROM historical_people_v1 ORDER BY name").fetchall()
        return [{**dict(row), "domains": json.loads(row["domains_json"])} for row in rows]

    def get_people(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        people = []
        with closing(self.connect_readonly()) as db:
            rows = db.execute("SELECT * FROM historical_people_v1 ORDER BY name").fetchall()
            for row in rows:
                person = dict(row)
                person["domains"] = json.loads(person.pop("domains_json"))
                person["limitations"] = json.loads(person.pop("limitations_json"))
                sources = db.execute("SELECT * FROM historical_sources_v1 WHERE person_id=? ORDER BY source_id", (row["person_id"],)).fetchall()
                person["sources"] = [dict(item) for item in sources]
                claims = db.execute("SELECT * FROM historical_claims_v1 WHERE person_id=? ORDER BY claim_id", (row["person_id"],)).fetchall()
                person["trajectory"] = []
                for claim in claims:
                    item = dict(claim)
                    for field in ("actions", "outcomes", "strategies", "constraints", "source_ids"):
                        item[field] = json.loads(item.pop(field + "_json"))
                    person["trajectory"].append(item)
                people.append(person)
        return people

    def save_match(self, profile: dict, results: list[dict]) -> str:
        self.ensure_schema()
        match_id = "hmatch_" + uuid.uuid4().hex[:18]
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO historical_matches_v1(match_id,profile_json,profile_sha256,results_json) VALUES(?,?,?,?)",
                (match_id, _json(profile), _sha(profile), _json(results)),
            )
        return match_id

    def adopt(self, match_id: str, person_id: str, claim_id: str, strategy: str, note: str) -> dict:
        if not self.path.is_file():
            raise ValueError("历史人物数据库不存在")
        with closing(self.connect()) as db:
            match = db.execute("SELECT results_json FROM historical_matches_v1 WHERE match_id=?", (match_id,)).fetchone()
        if not match:
            raise ValueError("匹配报告不存在")
        results = json.loads(match[0])
        valid = any(item["person_id"] == person_id and item["trajectory"]["claim_id"] == claim_id
                    for item in results)
        if not valid:
            raise ValueError("选择的策略不属于该匹配报告")
        if not strategy.strip() or len(strategy) > 1200:
            raise ValueError("迁移策略不能为空且不能超过 1200 字符")
        with closing(self.connect()) as db, db:
            adoption_id = "hadopt_" + uuid.uuid4().hex[:18]
            db.execute(
                "INSERT INTO historical_adoptions_v1(adoption_id,match_id,person_id,claim_id,strategy,user_note) VALUES(?,?,?,?,?,?)",
                (adoption_id, match_id, person_id, claim_id, strategy.strip(), note.strip()[:1000]),
            )
        return {"adoption_id": adoption_id, "person_id": person_id, "claim_id": claim_id, "active": True}

    def ingest_chunks(self, person_id: str, source_id: str, chunks: list[dict],
                      content_sha256: str, original_filename: str) -> dict[str, Any]:
        if not chunks:
            raise ValueError("没有可保存的史料分块")
        self.ensure_schema()
        with closing(self.connect()) as db, db:
            exists = db.execute(
                "SELECT 1 FROM historical_sources_v1 WHERE person_id=? AND source_id=?",
                (person_id, source_id),
            ).fetchone()
            if not exists:
                raise ValueError("source_id 不属于所选人物，先导入人物和史料元数据")
            db.execute("DELETE FROM historical_source_chunks_v1 WHERE source_id=?", (source_id,))
            for chunk in chunks:
                db.execute(
                    "INSERT INTO historical_source_chunks_v1(chunk_id,person_id,source_id,chunk_index,char_start,char_end,content,content_sha256,original_filename)"
                    " VALUES(?,?,?,?,?,?,?,?,?)",
                    ("hchunk_" + uuid.uuid4().hex[:18], person_id, source_id,
                     chunk["chunk_index"], chunk["char_start"], chunk["char_end"],
                     chunk["content"], content_sha256, original_filename[:240]),
                )
        return {"person_id": person_id, "source_id": source_id,
                "chunks": len(chunks), "content_sha256": content_sha256}

    def retrieve_chunks(self, person_id: str, query: str, top_k: int = 5) -> list[dict]:
        if not self.path.is_file():
            return []
        from app.historical.source_ingestion import retrieve_chunks
        with closing(self.connect_readonly()) as db:
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='historical_source_chunks_v1'"
            ).fetchone()
            if table is None:
                return []
            rows = db.execute(
                "SELECT c.chunk_id,c.person_id,c.source_id,c.chunk_index,c.char_start,c.char_end,c.content,"
                "s.title,s.publisher,s.url,s.locator "
                "FROM historical_source_chunks_v1 c JOIN historical_sources_v1 s ON s.source_id=c.source_id "
                "WHERE c.person_id=? ORDER BY c.source_id,c.chunk_index",
                (person_id,),
            ).fetchall()
        return retrieve_chunks(query, [dict(row) for row in rows], top_k=top_k)

    def status(self) -> dict[str, Any]:
        result = {"database_exists": self.path.is_file(), "people": 0, "sources": 0,
                  "trajectory_claims": 0, "source_chunks": 0, "matches": 0, "adopted_strategies": 0}
        if not self.path.is_file():
            return result
        with closing(self.connect_readonly()) as db:
            for table, key in (("historical_people_v1", "people"), ("historical_sources_v1", "sources"),
                               ("historical_claims_v1", "trajectory_claims"),
                               ("historical_matches_v1", "matches")):
                result[key] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            result["adopted_strategies"] = db.execute(
                "SELECT COUNT(*) FROM historical_adoptions_v1 WHERE active=1"
            ).fetchone()[0]
            has_chunks = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='historical_source_chunks_v1'"
            ).fetchone()
            result["source_chunks"] = db.execute(
                "SELECT COUNT(*) FROM historical_source_chunks_v1"
            ).fetchone()[0] if has_chunks else 0
        return result


class HistoricalMentorService:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "data" / "historical_mentors.db"
        self.store = HistoricalMentorStore(self.db_path)

    def status(self) -> dict[str, Any]:
        return self.store.status()

    def import_json(self, path: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
        source = Path(path).expanduser().resolve()
        if not source.is_file() or source.stat().st_size > 10 * 1024 * 1024:
            raise ValueError("JSON 文件不存在或超过 10 MB")
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
        return self.store.import_people(payload, overwrite=overwrite)

    def import_missing_json(self, path: str | Path) -> dict[str, Any]:
        """Add missing built-in people without overwriting user-curated records."""
        source = Path(path).expanduser().resolve()
        if not source.is_file() or source.stat().st_size > 10 * 1024 * 1024:
            raise ValueError("JSON 文件不存在或超过 10 MB")
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
        validated = validate_dataset(payload)
        existing = {item["person_id"] for item in self.store.list_people()}
        missing = [item for item in validated if item["person_id"] not in existing]
        skipped = [item["person_id"] for item in validated if item["person_id"] in existing]
        if not missing:
            return {"imported": [], "count": 0, "skipped_existing": skipped, "overwrite": False}
        result = self.store.import_people({"schema_version": 1, "people": missing})
        result["skipped_existing"] = skipped
        return result

    def import_payload(self, payload: Any, *, overwrite: bool = False) -> dict[str, Any]:
        return self.store.import_people(payload, overwrite=overwrite)

    def ingest_source_file(self, person_id: str, source_id: str, file_path: str | Path) -> dict[str, Any]:
        from app.historical.source_ingestion import extract_source_text, chunk_text
        source = Path(file_path).expanduser().resolve()
        text = extract_source_text(source)
        chunks = chunk_text(text)
        content_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return self.store.ingest_chunks(person_id, source_id, chunks, content_sha, source.name)

    def match(self, profile: dict[str, Any], limit: int = 10, *, persist: bool = True) -> dict[str, Any]:
        people = self.store.get_people()
        if not people:
            raise RuntimeError("历史人物资料库为空；请先导入带有来源和成长轨迹的 JSON 资料")
        results = rank_people(profile, people, limit=limit)
        for result in results:
            result["retrieved_evidence"] = self.store.retrieve_chunks(
                result["person_id"], profile["problem"], top_k=3
            )
        match_id = self.store.save_match(profile, results) if persist else ""
        return {"match_id": match_id, "profile_sha256": _sha(profile), "results": results,
                "notice": "匹配分数是可解释的启发式排序，不是人格诊断、成功概率或历史人物身份判断。"}

    def adopt_strategy(self, match_id: str, person_id: str, claim_id: str, strategy: str, note: str = "") -> dict:
        return self.store.adopt(match_id, person_id, claim_id, strategy, note)

    @staticmethod
    def load_confirmed_profile(memory_db: str | Path, session_id: str = "my_growth") -> dict[str, Any]:
        """Read only user-confirmed growth notes and user-authored questions."""
        path = Path(memory_db)
        profile: dict[str, Any] = {"problem": "", "current_stage": "", "strengths": [],
                                   "interests": [], "values": [], "goals": [], "constraints": []}
        if not path.is_file():
            return profile
        db = connect_sqlite_readonly(path, timeout=5, query_only=True, row_factory=None)
        try:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "adaptive_growth_notes_v1" in tables:
                rows = db.execute(
                    "SELECT category,content FROM adaptive_growth_notes_v1 WHERE session_id=? ORDER BY note_id DESC LIMIT 50",
                    (session_id,),
                ).fetchall()
                category_map = {"strength": "strengths", "interest": "interests", "value": "values", "goal": "goals"}
                for category, content in rows:
                    key = category_map.get(category)
                    if key and content and content not in profile[key]:
                        profile[key].append(str(content))
            if "adaptive_mentor_sessions_v1" in tables:
                row = db.execute(
                    "SELECT state_json FROM adaptive_mentor_sessions_v1 WHERE session_id=?", (session_id,)
                ).fetchone()
                if row:
                    state = json.loads(row[0])
                    task = state.get("task") or {}
                    profile["goals"] = list(dict.fromkeys(profile["goals"] + ([task.get("goal")] if task.get("goal") else [])))
                    history = state.get("history", [])
                    user_questions = [item.get("content", "") for item in history
                                      if isinstance(item, dict) and item.get("role") == "user" and item.get("content")]
                    if user_questions:
                        profile["problem"] = user_questions[-1]
        finally:
            db.close()
        return profile


def mentor_context_from_db(db_path: str | Path, question: str, *, max_items: int = 2) -> list[dict[str, str]]:
    """Only user-adopted historical strategies can influence Mentor context."""
    path = Path(db_path)
    if not path.is_file() or not isinstance(question, str) or not question.strip():
        return []
    db = connect_sqlite_readonly(path, timeout=3, query_only=True)
    try:
        rows = db.execute(
            "SELECT a.strategy,a.user_note,p.name,c.stage,c.source_ids_json "
            "FROM historical_adoptions_v1 a "
            "JOIN historical_people_v1 p ON p.person_id=a.person_id "
            "JOIN historical_claims_v1 c ON c.claim_id=a.claim_id "
            "WHERE a.active=1 ORDER BY a.created_at DESC LIMIT ?", (max_items * 4,),
        ).fetchall()
        query_tokens = tokens(question)
        result = []
        for row in rows:
            text = f"{row['strategy']} {row['stage']} {row['name']}"
            if query_tokens and not (query_tokens & tokens(text)):
                continue
            source_ids = json.loads(row["source_ids_json"])
            if not source_ids:
                continue
            placeholders = ",".join("?" for _ in source_ids)
            sources = db.execute(
                f"SELECT title,url FROM historical_sources_v1 WHERE source_id IN ({placeholders}) ORDER BY source_id",
                tuple(source_ids),
            ).fetchall()
            source_text = "；".join(f"{item['title']}（{item['url']}）" for item in sources)
            result.append({
                "category": "historical_mentor_strategy",
                "text": (
                    f"【用户已采纳的历史成长策略】人物：{row['name']}；阶段：{row['stage']}；"
                    f"可借鉴策略：{row['strategy']}；史料：{source_text}。"
                    "这是用户选择的启发性策略，不是对用户能力的事实判断，也不意味着历史情境与当前情境等同。"
                ),
            })
            if len(result) >= max_items:
                break
        return result
    finally:
        db.close()
