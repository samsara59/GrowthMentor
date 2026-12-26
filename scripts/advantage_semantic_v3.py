"""GrowthMentor V3: evidence-grounded semantic extraction and critique."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from app.core.sqlite_utils import readonly_sqlite
from app.core.value_codec import sha256_file, sha256_text as digest, strict_canonical_json as canonical

V2 = Path("reports/advantage_assets_v2")
INDEX = Path("data/knowledge/unified_knowledge/unified_knowledge_v1.sqlite3")
OUTPUT = Path("reports/advantage_semantic_v3")

PROMPT_VERSION = "advantage_v3_constitution_v1"
OLLAMA_URL = "http://127.0.0.1:11434"

CLAIM_TYPES = {
    "concept": {
        "definition", "behavior", "counterexample", "boundary"
    },
    "historical": {
        "context", "action", "outcome", "method", "boundary"
    },
}

PRINCIPLES = """
P1. 所有引用必须来自输入原文，不得编造。
P2. 历史人物的方法不能当作当前用户的能力。
P3. 兴趣、偏好、词语频率不等于真实能力。
P4. 区分原文事实、作者观点与模型推断。
P5. 不能根据单个事件断定稳定优势。
P6. 保留适用条件、局限和可能反例。
P7. 缺乏证据时必须拒绝形成结论。
"""


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(
        path.name + "." + os.urandom(5).hex() + ".tmp"
    )
    try:
        tmp.write_text(
            json.dumps(obj, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(
        path.name + "." + os.urandom(5).hex() + ".tmp"
    )
    try:
        with tmp.open("w", encoding="utf-8") as f:
            for obj in records:
                f.write(canonical(obj) + "\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_jsonl(path):
    return [
        json.loads(line)
        for line in path.read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]


@contextlib.contextmanager
def read_db(path):
    if not path.is_file():
        raise FileNotFoundError(str(path))

    with readonly_sqlite(path, timeout=10, query_only=True) as db:
        yield db


def source_row(db, record_id):
    row = db.execute(
        "SELECT id,domain,content,content_sha256,"
        "split,group_key FROM records WHERE id=?",
        (record_id,),
    ).fetchone()

    if row is None:
        raise ValueError(
            "Missing source: " + record_id
        )

    item = dict(row)

    if digest(item["content"]) != item["content_sha256"]:
        raise ValueError(
            "Source hash mismatch: " + record_id
        )

    return item


def load_v2(root):
    base = root / V2

    run_id = (
        base / "latest_run.txt"
    ).read_text(encoding="utf-8").strip()

    if not re.fullmatch(
        r"run_\d{8}T\d{6}Z_[a-f0-9]{8}",
        run_id,
    ):
        raise ValueError("Invalid V2 run identifier")

    folder = base / run_id

    manifest = json.loads(
        (folder / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    if (
        manifest.get("version") != "advantage_assets_v2"
        or manifest.get("run_id") != run_id
    ):
        raise ValueError("Invalid V2 manifest")

    source = root / INDEX
    if sha256_file(source) != manifest["source_index_sha256"]:
        raise ValueError(
            "V1 index changed after V2. "
            "Refusing stale-source processing."
        )

    taxonomy = load_jsonl(
        folder / "advantage_taxonomy_candidates_v1.jsonl"
    )
    events = load_jsonl(
        folder / "advantage_events_v1.jsonl"
    )

    return run_id, taxonomy, events


def create_tasks(root, db):
    run_id, taxonomy, events = load_v2(root)

    tasks = []
    blocked = []
    train_source_ids = set()

    for concept in taxonomy:
        cid = concept["concept_id"]
        label = concept["label"]

        sources = []
        groups = set()

        for anchor in concept["evidence_anchors"]:
            rid = anchor["source_record_id"]
            row = source_row(db, rid)

            if (
                anchor["quote"] not in row["content"]
                or anchor["source_content_sha256"]
                != row["content_sha256"]
            ):
                raise ValueError(
                    "Fabricated V2 anchor: " + rid
                )

            if row["split"] != "train":
                continue

            if row["group_key"] in groups:
                continue

            groups.add(row["group_key"])
            train_source_ids.add(rid)

            sources.append({
                "source_id": rid,
                "text": anchor["quote"][:650],
                "group": row["group_key"],
            })

            if len(sources) == 4:
                break

        task_id = "concept_" + cid

        if sources:
            tasks.append({
                "task_id": task_id,
                "type": "concept",
                "title": label,
                "sources": sources,
            })
        else:
            blocked.append({
                "task_id": task_id,
                "reason": "NO_TRAIN_EVIDENCE",
            })

    for event in events:
        if event["event_type"] not in {
            "historical_method", "historical_reference"
        }:
            continue

        rid = event["source_record_id"]
        row = source_row(db, rid)

        if (
            event["source_content_sha256"]
            != row["content_sha256"]
            or event["event_text"] != row["content"]
        ):
            raise ValueError(
                "Historical source mismatch: " + rid
            )

        task_id = "historical_" + event["event_id"]

        if row["split"] != "train":
            blocked.append({
                "task_id": task_id,
                "reason": "HOLDOUT_ISOLATED",
            })
            continue

        train_source_ids.add(rid)

        tasks.append({
            "task_id": task_id,
            "type": "historical",
            "title": "历史人物方法（非个人能力）",
            "sources": [{
                "source_id": rid,
                "text": row["content"][:2400],
                "group": row["group_key"],
            }],
        })

    tasks.sort(key=lambda x: x["task_id"])

    if len(tasks) != len({
        x["task_id"] for x in tasks
    }):
        raise ValueError("Duplicate task identifier")

    return run_id, tasks, blocked, train_source_ids


def extract_messages(task, previous=None, feedback=""):
    system = (
        "你是GrowthMentor的证据提炼智能体。\n"
        + PRINCIPLES
        + "\n只能输出JSON对象，格式为："
        '{"claims":[{"type":"behavior",'
        '"statement":"有原文支持的审慎陈述",'
        '"source_id":"来源ID",'
        '"quote":"原文连续引用"}]}。'
        "\n最多4条。没有证据就返回空claims。"
        "\nquote必须是source.text中的连续原文。"
        "\n概念允许definition/behavior/"
        "counterexample/boundary。"
        "\n历史方法允许context/action/"
        "outcome/method/boundary。"
        "\n禁止认定用户具有某项优势。"
    )

    user = "原始资料：" + canonical(task)

    if previous is not None:
        user += (
            "\n上一次候选："
            + canonical(previous)[:5000]
            + "\n必须修复的问题："
            + feedback[:1000]
        )

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def validate_claims(candidate, task):
    if (
        not isinstance(candidate, dict)
        or not isinstance(candidate.get("claims"), list)
    ):
        raise ValueError("Invalid extraction JSON")

    claims = candidate["claims"]

    if len(claims) > 4:
        raise ValueError("Too many claims")

    permitted = {
        x["source_id"]: x["text"]
        for x in task["sources"]
    }

    result = []
    seen = set()

    for i, item in enumerate(claims):
        if not isinstance(item, dict):
            raise ValueError("Claim must be object")

        typ = item.get("type")
        statement = item.get("statement")
        rid = item.get("source_id")
        quote = item.get("quote")

        if typ not in CLAIM_TYPES[task["type"]]:
            raise ValueError("Invalid claim type")

        if (
            not isinstance(statement, str)
            or not 5 <= len(statement.strip()) <= 350
        ):
            raise ValueError("Invalid statement")

        if rid not in permitted:
            raise ValueError("Unknown source ID")

        if (
            not isinstance(quote, str)
            or not 4 <= len(quote) <= 200
            or quote not in permitted[rid]
        ):
            raise ValueError(
                "Fabricated or misattributed quote"
            )

        key = (typ, rid, quote)

        if key in seen:
            raise ValueError("Duplicate evidence")

        seen.add(key)

        result.append({
            "claim_id": i,
            "type": typ,
            "statement": statement.strip(),
            "source_id": rid,
            "quote": quote,
            "semantic_status": "UNVERIFIED_MODEL_CLAIM",
        })

    return result


def critic_messages(task, claims):
    system = (
        "你是独立的优势研究批判模型。\n"
        + PRINCIPLES
        + "\n必须检查每条主张是否被原文支持。"
        "\n不可以把历史人物行为推断为用户能力。"
        "\n检查是否忽略反例、条件或局限。"
        "\n仅输出JSON："
        '{"verdict":"pass|revise|reject",'
        '"reason":"审查原因",'
        '"rejected_ids":[0]}。'
        "\n全部通过时rejected_ids必须为空数组。"
        "\n无法核实的主张必须revise或reject。"
    )

    user = canonical({
        "task_type": task["type"],
        "title": task["title"],
        "sources": task["sources"],
        "claims": claims,
    })

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def validate_critic(obj, claim_count):
    if (
        not isinstance(obj, dict)
        or obj.get("verdict")
        not in {"pass", "revise", "reject"}
    ):
        raise ValueError("Invalid critic verdict")

    reason = obj.get("reason")

    if (
        not isinstance(reason, str)
        or not 5 <= len(reason.strip()) <= 1000
    ):
        raise ValueError("Invalid critic reasoning")

    rejected = obj.get("rejected_ids")

    if (
        not isinstance(rejected, list)
        or any(
            type(i) is not int
            or i < 0
            or i >= claim_count
            for i in rejected
        )
    ):
        raise ValueError("Invalid rejected_ids")

    if obj["verdict"] == "pass" and rejected:
        raise ValueError(
            "Contradictory critic verdict"
        )

    return {
        "verdict": obj["verdict"],
        "reason": reason.strip(),
        "rejected_ids": sorted(set(rejected)),
    }


def parse_model_json(value):
    if not isinstance(value, str):
        raise ValueError("Empty model response")

    text = value.strip()

    if text.startswith("```"):
        text = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            text,
            flags=re.I,
        ).strip()

    obj = json.loads(text)

    if not isinstance(obj, dict):
        raise ValueError("Model output is not object")

    return obj


class OllamaClient:
    def __init__(self, extractor, critic, timeout):
        if (
            not extractor
            or not critic
            or extractor == critic
        ):
            raise ValueError(
                "Extractor and critic must be different models"
            )

        self.extractor = extractor
        self.critic = critic
        self.timeout = timeout

    def preflight(self):
        req = urllib.request.Request(
            OLLAMA_URL + "/api/tags",
            method="GET",
        )

        with urllib.request.urlopen(
            req, timeout=10
        ) as response:
            data = json.load(response)

        installed = {
            x.get("name")
            for x in data.get("models", [])
            if isinstance(x, dict)
        }

        missing = [
            model
            for model in (self.extractor, self.critic)
            if model not in installed
        ]

        if missing:
            raise RuntimeError(
                "Missing Ollama models: "
                + ", ".join(missing)
            )

    def ask(self, model, messages):
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "format": "json",
            "think": False,
            "options": {
                "temperature": 0,
                "num_predict": 750,
            },
        }

        req = urllib.request.Request(
            OLLAMA_URL + "/api/chat",
            data=json.dumps(
                payload,
                ensure_ascii=False,
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json"
            },
            method="POST",
        )

        with urllib.request.urlopen(
            req, timeout=self.timeout
        ) as response:
            obj = json.load(response)

        return parse_model_json(
            obj.get("message", {}).get("content", "")
        )


def process_task(task, client):
    history = []
    previous = None
    feedback = ""

    for attempt in (1, 2):
        print(
            "  EXTRACT", attempt, client.extractor,
            flush=True,
        )

        raw = client.ask(
            client.extractor,
            extract_messages(
                task, previous, feedback
            ),
        )

        history.append({
            "stage": "extract",
            "attempt": attempt,
            "response": raw,
        })

        try:
            claims = validate_claims(raw, task)

        except ValueError as exc:
            feedback = "EVIDENCE_GATE: " + str(exc)
            previous = raw

            if attempt == 2:
                return {
                    "status": "REJECTED_EVIDENCE",
                    "reason": feedback,
                    "claims": [],
                    "trace": history,
                }

            continue

        if not claims:
            return {
                "status": "INSUFFICIENT_EVIDENCE",
                "reason": "Extractor abstained",
                "claims": [],
                "trace": history,
            }

        print(
            "  CRITIC", attempt, client.critic,
            flush=True,
        )

        review_raw = client.ask(
            client.critic,
            critic_messages(task, claims),
        )

        history.append({
            "stage": "critic",
            "attempt": attempt,
            "response": review_raw,
        })

        try:
            review = validate_critic(
                review_raw, len(claims)
            )

        except ValueError as exc:
            feedback = "CRITIC_SCHEMA: " + str(exc)
            previous = raw

            if attempt == 2:
                return {
                    "status": "REJECTED_CRITIC",
                    "reason": feedback,
                    "claims": [],
                    "trace": history,
                }

            continue

        if review["verdict"] == "pass":
            return {
                "status": "CRITIC_ACCEPTED_UNVERIFIED",
                "reason": review["reason"],
                "claims": claims,
                "trace": history,
            }

        feedback = (
            "CRITIC_" + review["verdict"]
            + ": " + review["reason"]
        )
        previous = raw

        if (
            attempt == 2
            or review["verdict"] == "reject"
        ):
            return {
                "status": "REJECTED_CRITIC",
                "reason": feedback,
                "claims": [],
                "trace": history,
            }

    raise RuntimeError("Unreachable state")


def run_directory(root, run_id, extractor, critic):
    key = digest(canonical([
        run_id,
        extractor,
        critic,
        PROMPT_VERSION,
    ]))[:16]

    return root / OUTPUT / ("run_" + key)


def finalize(folder, tasks, blocked, source_run, extractor, critic):
    statuses = Counter()
    accepted = []
    rejected = list(blocked)
    pending = []

    for task in tasks:
        path = (
            folder / "tasks"
            / (task["task_id"] + ".json")
        )

        if not path.is_file():
            pending.append(task["task_id"])
            continue

        result = json.loads(
            path.read_text(encoding="utf-8")
        )

        if result.get("task_hash") != digest(
            canonical(task)
        ):
            raise ValueError(
                "Cached task fingerprint mismatch"
            )

        status = result["status"]
        statuses[status] += 1

        if status == "CRITIC_ACCEPTED_UNVERIFIED":
            for claim in result["claims"]:
                accepted.append({
                    "task_id": task["task_id"],
                    "kind": task["type"],
                    "title": task["title"],
                    **claim,
                    "review_status":
                        "INDEPENDENT_MODEL_CRITIC_PASS_NOT_GOLD",
                    "train_eligible": False,
                    "semantic_gold": False,
                    "extractor_model": extractor,
                    "critic_model": critic,
                })

        else:
            if result.get("claims"):
                raise ValueError(
                    "Rejected task contains claims"
                )

            rejected.append({
                "task_id": task["task_id"],
                "status": status,
                "reason": result.get("reason", ""),
            })

    save_jsonl(
        folder / "semantic_candidates.jsonl",
        accepted,
    )
    save_jsonl(
        folder / "rejected_or_blocked.jsonl",
        rejected,
    )

    manifest = {
        "version": "advantage_semantic_v3",
        "source_v2_run": source_run,
        "extractor_model": extractor,
        "critic_model": critic,
        "prompt_version": PROMPT_VERSION,
        "task_count": len(tasks),
        "processed": len(tasks) - len(pending),
        "pending": len(pending),
        "blocked_source_count": len(blocked),
        "status_counts": dict(statuses),
        "critic_accepted_claims": len(accepted),
        "semantic_gold_labels": 0,
        "train_eligible_labels": 0,
        "semantic_matching_accuracy": "NOT_MEASURED",
        "holdout_evaluation": "NOT_STARTED",
        "personal_strengths_confirmed": 0,
        "model_training": False,
        "production_rsi_modified": False,
        "source_databases_modified": False,
        "status": (
            "COMPLETE"
            if not pending
            else "INCOMPLETE"
        ),
    }

    save_json(folder / "manifest.json", manifest)
    return manifest


def execute(root, extractor, critic, timeout, limit, all_items):
    client = OllamaClient(
        extractor, critic, timeout
    )

    with read_db(root / INDEX) as db:
        source_run, tasks, blocked, source_ids = (
            create_tasks(root, db)
        )

        folder = run_directory(
            root, source_run, extractor, critic
        )
        folder.mkdir(parents=True, exist_ok=True)

        lock = folder / ".running.lock"

        try:
            fd = os.open(
                lock,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            )
        except FileExistsError:
            raise RuntimeError(
                "Another V3 process may be running"
            )

        try:
            with os.fdopen(fd, "w") as f:
                f.write(str(os.getpid()))

            save_json(
                folder / "input_manifest.json",
                {
                    "source_v2_run": source_run,
                    "task_count": len(tasks),
                    "blocked": blocked,
                    "train_source_ids":
                        sorted(source_ids),
                    "holdout_sent_to_models": False,
                    "personal_events_sent_to_models": False,
                },
            )

            remaining = [
                task for task in tasks
                if not (
                    folder / "tasks"
                    / (task["task_id"] + ".json")
                ).exists()
            ]

            selected = (
                remaining
                if all_items
                else remaining[:max(1, limit)]
            )

            print(
                "TASKS:", len(tasks),
                "REMAINING:", len(remaining),
                "SELECTED:", len(selected),
                "BLOCKED:", len(blocked),
                flush=True,
            )

            if selected:
                client.preflight()

            for i, task in enumerate(
                selected, start=1
            ):
                print(
                    "\nTASK",
                    str(i) + "/" + str(len(selected)),
                    task["type"],
                    task["title"],
                    flush=True,
                )

                try:
                    result = process_task(
                        task, client
                    )

                except (
                    urllib.error.URLError,
                    TimeoutError,
                    OSError,
                    ValueError,
                    KeyError,
                ) as exc:
                    print(
                        "RETRYABLE_MODEL_ERROR:",
                        type(exc).__name__,
                        str(exc)[:350],
                        flush=True,
                    )
                    continue

                result.update({
                    "task_id": task["task_id"],
                    "task_hash": digest(
                        canonical(task)
                    ),
                    "sources_used": [
                        x["source_id"]
                        for x in task["sources"]
                    ],
                })

                save_json(
                    folder / "tasks"
                    / (task["task_id"] + ".json"),
                    result,
                )

                print(
                    "RESULT:", result["status"],
                    "CLAIMS:", len(result["claims"]),
                    flush=True,
                )

            manifest = finalize(
                folder, tasks, blocked,
                source_run, extractor, critic
            )

            print(
                json.dumps(
                    manifest,
                    ensure_ascii=False,
                    indent=2,
                ),
                flush=True,
            )

            print("OUTPUT:", folder, flush=True)
            return manifest

        finally:
            lock.unlink(missing_ok=True)


def verify(root, extractor, critic):
    with read_db(root / INDEX) as db:
        source_run, tasks, blocked, _ = (
            create_tasks(root, db)
        )

        folder = run_directory(
            root, source_run, extractor, critic
        )

        if not folder.is_dir():
            raise FileNotFoundError(
                "V3 output missing"
            )

        manifest = finalize(
            folder, tasks, blocked,
            source_run, extractor, critic
        )

        task_map = {
            x["task_id"]: x
            for x in tasks
        }

        claims = load_jsonl(
            folder / "semantic_candidates.jsonl"
        )

        for claim in claims:
            if (
                claim["semantic_gold"]
                or claim["train_eligible"]
            ):
                raise ValueError(
                    "Unverified label promoted to gold"
                )

            task = task_map[claim["task_id"]]

            validate_claims(
                {
                    "claims": [{
                        key: claim[key]
                        for key in (
                            "type",
                            "statement",
                            "source_id",
                            "quote",
                        )
                    }]
                },
                task,
            )

            source = source_row(
                db, claim["source_id"]
            )

            if source["split"] != "train":
                raise ValueError(
                    "Holdout source leaked"
                )

        result = {
            "status": "PASS",
            "claims_verified": len(claims),
            "tasks_pending": manifest["pending"],
            "semantic_accuracy": "NOT_MEASURED",
            "semantic_gold_labels": 0,
            "output": str(folder),
        }

        print(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
            )
        )
        return result


def self_test():
    task = {
        "task_id": "test",
        "type": "concept",
        "title": "创新力",
        "sources": [{
            "source_id": "a",
            "text": "通过反复尝试新方案发现问题，但仍需验证结果。",
            "group": "book:a",
        }],
    }

    good = {
        "claims": [{
            "type": "behavior",
            "statement":
                "材料描述了尝试新方案的行为，但不能证实稳定优势。",
            "source_id": "a",
            "quote": "反复尝试新方案",
        }]
    }

    assert len(
        validate_claims(good, task)
    ) == 1

    fake = {
        "claims": [{
            **good["claims"][0],
            "quote": "不存在于原文的引用",
        }]
    }

    try:
        validate_claims(fake, task)
        raise AssertionError(
            "Fake quote incorrectly accepted"
        )
    except ValueError:
        pass

    class FakeClient:
        extractor = "model_A"
        critic = "model_B"

        def __init__(self, decision):
            self.decision = decision

        def ask(self, model, messages):
            if model == self.extractor:
                return good

            return {
                "verdict": self.decision,
                "reason": "已经检查来源证据",
                "rejected_ids": [],
            }

    a = process_task(
        task, FakeClient("pass")
    )
    assert (
        a["status"]
        == "CRITIC_ACCEPTED_UNVERIFIED"
    )

    b = process_task(
        task, FakeClient("reject")
    )
    assert b["status"] == "REJECTED_CRITIC"
    assert b["claims"] == []

    try:
        validate_critic(
            {
                "verdict": "pass",
                "reason": "错误的审查结果",
                "rejected_ids": [0],
            },
            1,
        )
        raise AssertionError(
            "Contradictory critic accepted"
        )
    except ValueError:
        pass

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.sqlite3"

        with contextlib.closing(
            sqlite3.connect(path)
        ) as db, db:
            db.execute(
                "CREATE TABLE sample(id INTEGER)"
            )
            db.execute(
                "INSERT INTO sample VALUES(1)"
            )

        with read_db(path) as db:
            count = db.execute(
                "SELECT count(*) FROM sample"
            ).fetchone()[0]

            assert count == 1

    assert parse_model_json(
        '```json\n{"claims":[]}\n```'
    ) == {"claims": []}

    print(
        "V3 SELF TEST: PASS",
        "MODEL CALLS: 0",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()

    modes = parser.add_mutually_exclusive_group(
        required=True
    )

    modes.add_argument(
        "--self-test",
        action="store_true",
    )
    modes.add_argument(
        "--run",
        action="store_true",
    )
    modes.add_argument(
        "--verify",
        action="store_true",
    )

    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    parser.add_argument(
        "--extractor",
        default="qwen3:4b",
    )
    parser.add_argument(
        "--critic",
        default="gemma3:4b",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=150,
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=3,
    )
    parser.add_argument(
        "--all",
        action="store_true",
    )

    args = parser.parse_args()
    root = args.root.resolve()

    if args.self_test:
        self_test()

    elif args.run:
        result = execute(
            root,
            args.extractor,
            args.critic,
            args.timeout,
            args.limit,
            args.all,
        )

        if result["pending"]:
            print(
                "INCOMPLETE: rerun with --run --all "
                "to resume pending tasks",
                flush=True,
            )
            sys.exit(2)

    else:
        verify(
            root,
            args.extractor,
            args.critic,
        )


if __name__ == "__main__":
    main()