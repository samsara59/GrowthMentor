"""GrowthMentor unified Dataset+RAG bridge. Originals: read only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.record_origin import example_source

DBS = {
    "books": "data/chroma/chroma.sqlite3",
    "historical": "data/historical_mentors.db",
    "knowledge": "data/knowledge.db",
    "evidence": "data/superagent_evidence.db",
    "transfer": "data/superagent_experience.db",
    "personal": "data/user_memory.db",
}

SCHEMA = """
CREATE TABLE records(
    id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    evidence_class TEXT NOT NULL,
    source_db TEXT NOT NULL,
    source_table TEXT NOT NULL,
    source_key TEXT NOT NULL,
    locator TEXT NOT NULL,
    group_key TEXT NOT NULL,
    split TEXT NOT NULL,
    review_status TEXT NOT NULL,
    train_eligible INTEGER NOT NULL,
    content TEXT NOT NULL,
    content_sha256 TEXT NOT NULL
);
CREATE INDEX idx_records_domain
ON records(domain,split);
"""


def digest(value):
    return hashlib.sha256(
        str(value).encode("utf-8")
    ).hexdigest()


def readonly(path):
    if not path.is_file():
        return None

    db = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=8,
    )
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


def has_table(db, name):
    return db.execute(
        "SELECT 1 FROM sqlite_master "
        "WHERE type='table' AND name=?",
        (name,),
    ).fetchone() is not None


def split_group(key):
    value = int(digest(key)[:8], 16) % 100

    if value < 80:
        return "train"
    if value < 90:
        return "validation"
    return "test"


def clean(value):
    return re.sub(
        r"\s+", " ", str(value or "")
    ).strip()[:4000]


def collect(root, stats):
    for domain, relative in DBS.items():
        path = root / relative

        if not path.is_file():
            stats["sources"][domain] = "MISSING"
            continue

        stats["sources"][domain] = "READ_ONLY"

        with closing(readonly(path)) as db:
            try:
                if domain == "books":
                    if not has_table(db, "embedding_metadata"):
                        raise RuntimeError("Chroma metadata missing")

                    columns = {
                        x["name"]
                        for x in db.execute(
                            "PRAGMA table_info(embedding_metadata)"
                        )
                    }

                    if not {
                        "id", "key", "string_value"
                    }.issubset(columns):
                        raise RuntimeError("Chroma schema changed")

                    sql = """
                    SELECT id,
                      MAX(CASE WHEN key='chroma:document'
                          THEN string_value END) AS content,
                      MAX(CASE WHEN key='source'
                          THEN string_value END) AS source,
                      MAX(CASE WHEN key='location'
                          THEN string_value END) AS locator,
                      MAX(CASE WHEN key='chunk_index'
                          THEN string_value END) AS chunk_index
                    FROM embedding_metadata
                    GROUP BY id
                    """

                    for row in db.execute(sql):
                        if not row["content"]:
                            continue

                        source = str(
                            row["source"]
                            or row["locator"]
                            or "unknown"
                        )

                        locator = (
                            str(row["locator"] or source)
                            + "#chunk="
                            + str(row["chunk_index"] or "")
                        )

                        yield (
                            "document_reference",
                            "external_reference",
                            relative,
                            "embedding_metadata",
                            str(row["id"]),
                            locator,
                            "book:" + source,
                            "raw_indexed",
                            False,
                            row["content"],
                        )

                elif domain == "historical":
                    if (
                        has_table(db, "historical_source_chunks_v1")
                        and has_table(db, "historical_sources_v1")
                    ):
                        sql = """
                        SELECT c.chunk_id,c.person_id,c.source_id,
                               c.chunk_index,c.content,
                               s.title,s.locator,
                               s.verification_status
                        FROM historical_source_chunks_v1 c
                        JOIN historical_sources_v1 s
                          ON s.source_id=c.source_id
                        """

                        for row in db.execute(sql):
                            yield (
                                "historical_reference",
                                "historical_document",
                                relative,
                                "historical_source_chunks_v1",
                                str(row["chunk_id"]),
                                str(row["title"])
                                + " / "
                                + str(row["locator"])
                                + " / chunk="
                                + str(row["chunk_index"]),
                                "historical:" + str(row["source_id"]),
                                str(row["verification_status"]),
                                False,
                                row["content"],
                            )

                    if (
                        has_table(db, "historical_claims_v1")
                        and has_table(db, "historical_sources_v1")
                    ):
                        valid = {
                            str(x["source_id"])
                            for x in db.execute(
                                "SELECT source_id "
                                "FROM historical_sources_v1"
                            )
                        }

                        for row in db.execute(
                            "SELECT * FROM historical_claims_v1"
                        ):
                            refs = json.loads(
                                row["source_ids_json"] or "[]"
                            )

                            if not refs or any(
                                str(x) not in valid for x in refs
                            ):
                                continue

                            content = (
                                "阶段:" + str(row["stage"])
                                + " 情境:" + str(row["context"])
                                + " 行动:" + str(row["actions_json"])
                                + " 结果:" + str(row["outcomes_json"])
                                + " 方法:" + str(row["strategies_json"])
                                + " 限制:" + str(row["constraints_json"])
                            )

                            yield (
                                "historical_method",
                                "historical_claim",
                                relative,
                                "historical_claims_v1",
                                str(row["claim_id"]),
                                "source_ids="
                                + ",".join(map(str, refs)),
                                "historical-claim:"
                                + str(row["person_id"]),
                                str(row["evidence_level"]),
                                False,
                                content,
                            )

                elif domain == "knowledge":
                    if not has_table(db, "knowledge_reviews"):
                        continue

                    sql = """
                    SELECT item_id,concept,review_status,knowledge_json
                    FROM knowledge_reviews
                    """

                    for row in db.execute(sql):
                        status = str(
                            row["review_status"]
                        ).lower()

                        if status not in {
                            "accepted", "approved", "verified"
                        }:
                            continue

                        yield (
                            "theory_rule",
                            "reviewed_theory",
                            relative,
                            "knowledge_reviews",
                            str(row["item_id"]),
                            str(row["concept"]),
                            "knowledge:" + str(row["item_id"]),
                            status,
                            False,
                            row["knowledge_json"],
                        )

                elif domain == "evidence":
                    if not has_table(db, "evidence_cards_v1"):
                        continue

                    sql = """
                    SELECT evidence_id,source_type,source_ref,
                           title,summary,review_status,
                           actor_attribution,source_fingerprint
                    FROM evidence_cards_v1
                    WHERE review_status='accepted'
                    """

                    for row in db.execute(sql):
                        actor = str(
                            row["actor_attribution"]
                        ).lower()

                        personal = actor in {
                            "user",
                            "self",
                            "user_confirmed",
                            "personal",
                            "user_self",
                        }

                        yield (
                            "personal_evidence"
                            if personal else "project_evidence",
                            "reviewed_source_evidence"
                            if personal else "attribution_unconfirmed",
                            relative,
                            "evidence_cards_v1",
                            str(row["evidence_id"]),
                            str(row["source_ref"]),
                            "source:"
                            + str(row["source_fingerprint"]),
                            "accepted;actor=" + actor,
                            False,
                            str(row["title"])
                            + " "
                            + str(row["summary"]),
                        )

                elif domain == "transfer":
                    if not has_table(
                        db, "cross_project_patterns_v1"
                    ):
                        continue

                    sql = """
                    SELECT pattern_id,actor_scope,name,
                           mechanism,conditions,boundaries,
                           transfer_hypothesis,next_test,status
                    FROM cross_project_patterns_v1
                    WHERE status='accepted'
                    """

                    for row in db.execute(sql):
                        content = (
                            "模式:" + str(row["name"])
                            + " 机制:" + str(row["mechanism"])
                            + " 条件:" + str(row["conditions"])
                            + " 边界:" + str(row["boundaries"])
                            + " 迁移假设:"
                            + str(row["transfer_hypothesis"])
                            + " 下次测试:" + str(row["next_test"])
                        )

                        yield (
                            "cross_project_method",
                            "accepted_transfer_hypothesis",
                            relative,
                            "cross_project_patterns_v1",
                            str(row["pattern_id"]),
                            "actor_scope="
                            + str(row["actor_scope"]),
                            "transfer:" + str(row["pattern_id"]),
                            "accepted_hypothesis_not_verified",
                            False,
                            content,
                        )

                elif domain == "personal":
                    if not has_table(db, "agent_sessions"):
                        continue

                    for row in db.execute(
                        "SELECT session_id,snapshot_json "
                        "FROM agent_sessions"
                    ):
                        sid = str(row["session_id"])

                        if example_source(sid) or re.search(
                            r"(?i)demo|test|fixture|lesson\d+",
                            sid,
                        ):
                            continue

                        try:
                            state = json.loads(
                                row["snapshot_json"]
                            )
                        except (TypeError, ValueError):
                            continue

                        if not isinstance(state, dict):
                            continue

                        experiences = state.get(
                            "experiences", []
                        )

                        if not isinstance(experiences, list):
                            continue

                        for i, exp in enumerate(
                            experiences[:100]
                        ):
                            if not isinstance(exp, dict):
                                continue

                            if not exp.get("action"):
                                continue

                            content = (
                                "情境:"
                                + str(exp.get("situation", ""))
                                + " 行为:"
                                + str(exp.get("action", ""))
                                + " 结果:"
                                + str(exp.get("outcome", ""))
                            )

                            yield (
                                "personal_self_report",
                                "unverified_personal_self_report",
                                relative,
                                "agent_sessions",
                                sid + ":experience:" + str(i),
                                "snapshot_json.experiences["
                                + str(i) + "]",
                                "personal-session:" + sid,
                                "self_report_not_verified",
                                False,
                                content,
                            )

            except (
                sqlite3.Error,
                RuntimeError,
                ValueError,
                KeyError,
            ) as exc:
                stats["sources"][domain] = (
                    "SCHEMA_BLOCKED: " + str(exc)[:180]
                )
                continue


def build(root):
    out = root / "data" / "knowledge" / "unified_knowledge"
    out.mkdir(parents=True, exist_ok=True)

    target = out / "unified_knowledge_v1.sqlite3"
    temporary = out / (
        "unified_knowledge_v1."
        + os.urandom(5).hex()
        + ".tmp"
    )

    stats = {
        "sources": {},
        "domains": {},
        "splits": {},
        "records": 0,
        "train_eligible": 0,
        "original_databases_modified": False,
        "model_calls": 0,
    }

    try:
        with closing(sqlite3.connect(temporary)) as db:
            db.executescript(SCHEMA)

            try:
                db.execute(
                    "CREATE VIRTUAL TABLE fts USING "
                    "fts5(content,tokenize='trigram')"
                )
                use_fts = True
            except sqlite3.OperationalError:
                use_fts = False

            for item in collect(root, stats):
                (
                    domain,
                    evidence_class,
                    source_db,
                    source_table,
                    source_key,
                    locator,
                    group,
                    status,
                    eligible,
                    content,
                ) = item

                content = clean(content)

                if len(content) < 6:
                    continue

                record_id = "uk_" + digest(
                    "|".join((
                        source_db,
                        source_table,
                        source_key,
                    ))
                )[:24]

                cursor = db.execute("""
                    INSERT OR IGNORE INTO records(
                        id,domain,evidence_class,source_db,
                        source_table,source_key,locator,
                        group_key,split,review_status,
                        train_eligible,content,content_sha256
                    )
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    record_id,
                    domain,
                    evidence_class,
                    source_db,
                    source_table,
                    source_key,
                    clean(locator)[:500],
                    group,
                    split_group(group),
                    status,
                    int(bool(eligible)),
                    content,
                    digest(content),
                ))

                if cursor.rowcount:
                    stats["records"] += 1

                    if use_fts:
                        db.execute(
                            "INSERT INTO fts(rowid,content) "
                            "VALUES(?,?)",
                            (cursor.lastrowid, content),
                        )

            db.commit()

        os.replace(temporary, target)

        with closing(sqlite3.connect(target)) as db:
            stats["domains"] = {
                row[0]: row[1]
                for row in db.execute(
                    "SELECT domain,count(*) "
                    "FROM records GROUP BY domain"
                )
            }

            stats["splits"] = {
                row[0]: row[1]
                for row in db.execute(
                    "SELECT split,count(*) "
                    "FROM records GROUP BY split"
                )
            }

            stats["train_eligible"] = db.execute(
                "SELECT count(*) FROM records "
                "WHERE train_eligible=1"
            ).fetchone()[0]

            stats["search_mode"] = (
                "sqlite_fts5_trigram"
                if use_fts
                else "sqlite_like_fallback"
            )

            export_tmp = out / "corpus_dataset.jsonl.tmp"

            with export_tmp.open(
                "w", encoding="utf-8"
            ) as file:
                db.row_factory = sqlite3.Row

                for row in db.execute(
                    "SELECT * FROM records ORDER BY id"
                ):
                    record = dict(row)
                    record["data_role"] = (
                        "retrieval_corpus_not_supervised_label"
                    )

                    file.write(
                        json.dumps(
                            record, ensure_ascii=False
                        ) + "\n"
                    )

            os.replace(
                export_tmp,
                out / "corpus_dataset.jsonl",
            )

        manifest = {
            "version": "unified_knowledge_v1",
            "built_at": datetime.now(
                timezone.utc
            ).isoformat(),
            **stats,
            "privacy": "local_only",
            "holdout": "source_group_deterministic",
            "automatic_training": False,
            "original_chroma_embeddings_unchanged": True,
        }

        (out / "manifest.json").write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        print(json.dumps(
            manifest, ensure_ascii=False, indent=2
        ))

        print(
            "DATASET:",
            out / "corpus_dataset.jsonl",
        )
        print("LOCAL_RAG_INDEX:", target)

    finally:
        if temporary.exists():
            temporary.unlink()


def search(root, query, limit):
    target = (
        root / "data" / "knowledge" / "unified_knowledge"
        / "unified_knowledge_v1.sqlite3"
    )

    if not target.exists():
        raise SystemExit("Run --build first")

    with closing(readonly(target)) as db:
        terms = [
            x for x in re.split(r"\s+", query.strip())
            if x
        ]

        if not terms:
            raise SystemExit("Search query empty")

        conditions = " OR ".join(
            ["content LIKE ?"] * len(terms)
        )

        sql = (
            "SELECT domain,evidence_class,source_db,"
            "source_table,source_key,locator,"
            "review_status,split,content "
            "FROM records WHERE "
            + conditions
            + " LIMIT ?"
        )

        rows = db.execute(
            sql,
            ["%" + term + "%" for term in terms]
            + [max(limit * 25, 80)],
        ).fetchall()

        scored = []

        for row in rows:
            content = row["content"].casefold()

            score = sum(
                content.count(term.casefold())
                for term in terms
            )

            scored.append((score, dict(row)))

        scored.sort(
            key=lambda item: (
                -item[0],
                item[1]["source_key"],
            )
        )

        output = {
            "query": query,
            "matches": [
                {"score": score, **row}
                for score, row in scored[:limit]
            ],
            "note": (
                "Source-grounded retrieval only; "
                "no automatic personal strength conclusion"
            ),
        }

        print(json.dumps(
            output, ensure_ascii=False, indent=2
        ))


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--root",
        default=str(
            Path(__file__).resolve().parents[1]
        ),
    )

    group = parser.add_mutually_exclusive_group(
        required=True
    )

    group.add_argument(
        "--build", action="store_true"
    )
    group.add_argument("--search")

    parser.add_argument(
        "--limit", type=int, default=5
    )

    args = parser.parse_args()
    root = Path(args.root).resolve()

    if args.build:
        build(root)
    else:
        search(
            root,
            args.search,
            max(1, min(20, args.limit)),
        )


if __name__ == "__main__":
    main()