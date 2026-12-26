from pathlib import Path
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def package_status():
    names = [
        "torch", "transformers", "peft",
        "accelerate", "datasets", "bitsandbytes"
    ]
    return {
        name: importlib.util.find_spec(name) is not None
        for name in names
    }

def gpu_status():
    result = {"available": False, "devices": [], "error": None}
    try:
        import torch
        result["torch_version"] = torch.__version__
        result["available"] = torch.cuda.is_available()
        if result["available"]:
            for i in range(torch.cuda.device_count()):
                prop = torch.cuda.get_device_properties(i)
                result["devices"].append({
                    "index": i,
                    "name": prop.name,
                    "total_memory_gb": round(
                        prop.total_memory / 1024**3, 2
                    )
                })
    except Exception as exc:
        result["error"] = str(exc)
    return result

def sqlite_status(path, selected_tables=None):
    if not path.is_file():
        return {"exists": False, "tables": {}}

    result = {"exists": True, "tables": {}}

    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        db = sqlite3.connect(uri, uri=True)
        names = [
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        ]

        selected = selected_tables or names

        for name in selected:
            if name in names:
                quoted = '"' + name.replace('"', '""') + '"'
                count = db.execute(
                    f"SELECT COUNT(*) FROM {quoted}"
                ).fetchone()[0]
                result["tables"][name] = count

        db.close()
    except Exception as exc:
        result["error"] = str(exc)

    return result

def model_dir_status(path):
    path = Path(path).expanduser()

    if not path.is_dir():
        return None

    config = path / "config.json"
    tokenizer = any(
        (path / name).is_file()
        for name in (
            "tokenizer.json",
            "tokenizer.model",
            "tokenizer_config.json"
        )
    )
    weights = any(path.glob("*.safetensors")) or any(
        path.glob("pytorch_model*.bin")
    )

    return {
        "path": str(path.resolve()),
        "config": config.is_file(),
        "tokenizer": tokenizer,
        "weights": weights,
        "valid": config.is_file() and tokenizer and weights
    }

def discover_models():
    candidates = []
    configured = os.getenv("GROWTHMENTOR_BASE_MODEL", "").strip()

    if configured:
        item = model_dir_status(configured)
        candidates.append(item or {
            "path": configured,
            "valid": False
        })

    roots = [
        ROOT / "models",
        Path.home() / ".cache" / "huggingface" / "hub",
        Path(r"D:\models")
    ]

    hf_home = os.getenv("HF_HOME")
    if hf_home:
        roots.append(Path(hf_home))

    seen = set()

    for root in roots:
        if not root.is_dir():
            continue

        directories = [root]

        try:
            directories += [
                p for p in root.iterdir() if p.is_dir()
            ]

            for model_root in list(directories):
                if model_root.name.startswith("models--"):
                    snapshots = model_root / "snapshots"
                    if snapshots.is_dir():
                        directories += [
                            p for p in snapshots.iterdir()
                            if p.is_dir()
                        ]

        except OSError:
            continue

        for directory in directories:
            if not (directory / "config.json").is_file():
                continue

            key = str(directory.resolve()).lower()
            if key in seen:
                continue

            seen.add(key)
            item = model_dir_status(directory)

            if item:
                candidates.append(item)

    return candidates[:30]

def ollama_status():
    executable = shutil.which("ollama")
    if not executable:
        return {"available": False}

    try:
        result = subprocess.run(
            [executable, "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30
        )
        return {
            "available": result.returncode == 0,
            "models": result.stdout[:10000],
            "error": result.stderr[:1000]
        }
    except Exception as exc:
        return {"available": False, "error": str(exc)}

def chroma_status():
    path = ROOT / "data" / "chroma"

    if not path.is_dir():
        return {"available": False, "reason": "Chroma目录不存在"}

    try:
        import chromadb
        client = chromadb.PersistentClient(path=str(path))

        collections = []

        for item in client.list_collections():
            name = item.name if hasattr(item, "name") else str(item)
            collection = client.get_collection(name)
            collections.append({
                "name": name,
                "count": collection.count()
            })

        return {
            "available": True,
            "collections": collections
        }
    except Exception as exc:
        return {"available": False, "error": str(exc)}

def accepted_dataset_status():
    roots = [
        ROOT / "data" / "training",
        ROOT / "data" / "datasets",
        ROOT / "artifacts" / "parameter_rsi" / "datasets"
    ]

    datasets = []

    for base in roots:
        if not base.is_dir():
            continue

        for path in base.glob("*.jsonl"):
            valid = 0
            groups = set()
            invalid = 0

            try:
                for line in path.read_text(
                    encoding="utf-8-sig"
                ).splitlines():
                    if not line.strip():
                        continue

                    record = json.loads(line)

                    accepted = (
                        isinstance(record.get("instruction"), str)
                        and bool(record["instruction"].strip())
                        and isinstance(record.get("output"), str)
                        and bool(record["output"].strip())
                        and bool(record.get("source_ref"))
                        and bool(record.get("source_group"))
                        and record.get("review_status") == "accepted"
                        and record.get("actor_attribution") == "user"
                        and record.get("privacy_reviewed") is True
                    )

                    if accepted:
                        valid += 1
                        groups.add(record["source_group"])
                    else:
                        invalid += 1

                datasets.append({
                    "path": str(path),
                    "accepted_samples": valid,
                    "source_groups": len(groups),
                    "invalid_samples": invalid,
                    "ready": valid >= 30 and len(groups) >= 5
                })
            except Exception as exc:
                datasets.append({
                    "path": str(path),
                    "error": str(exc)
                })

    return datasets

def count_sources(path):
    if not path.is_dir():
        return {"exists": False, "files": 0}

    suffixes = {".pdf", ".txt", ".md"}
    files = [
        p for p in path.rglob("*")
        if p.is_file() and p.suffix.lower() in suffixes
    ]

    return {
        "exists": True,
        "files": len(files),
        "by_type": {
            suffix: sum(
                p.suffix.lower() == suffix for p in files
            )
            for suffix in sorted(suffixes)
        }
    }

def main():
    user_db = sqlite_status(
        ROOT / "data" / "user_memory.db",
        [
            "adaptive_growth_notes_v1",
            "adaptive_practice_logs_v1",
            "adaptive_mentor_sessions_v1",
            "agent_sessions"
        ]
    )

    engine_db = sqlite_status(
        ROOT / "data" / "superagent_engine.db",
        [
            "brain_runs_v1",
            "project_events_v1",
            "tickets",
            "ticket_events"
        ]
    )

    p6_db = sqlite_status(
        ROOT / "data" / "superagent_parameter_rsi.db"
    )

    packages = package_status()
    gpu = gpu_status()
    models = discover_models()
    datasets = accepted_dataset_status()

    mao_dir = Path(os.getenv(
        "MAO_RSI_SOURCE_DIR",
        str(Path.home() / "GrowthMentor" / "sources" / "history")
    ))

    strength_dir = ROOT / "books"

    report = {
        "project": str(ROOT),
        "python": sys.executable,
        "packages": packages,
        "gpu": gpu,
        "ollama": ollama_status(),
        "huggingface_models": models,
        "chroma": chroma_status(),
        "mao_corpus": count_sources(mao_dir),
        "strength_books": count_sources(strength_dir),
        "user_memory": user_db,
        "superagent_engine": engine_db,
        "p6_database": p6_db,
        "p6_training_datasets": datasets,
        "source_code": {
            "assessment": (
                ROOT / "app" / "assessment" / "assessor.py"
            ).is_file(),
            "p5": (
                ROOT / "app" / "superagent" / "nonparametric_rsi.py"
            ).is_file(),
            "p6": (
                ROOT / "app" / "superagent" / "parameter_rsi.py"
            ).is_file(),
            "p6_trainer": (
                ROOT / "app" / "superagent" / "parameter_rsi_trainer.py"
            ).is_file(),
            "p7": (
                ROOT / "app" / "superagent" / "architecture_rsi.py"
            ).is_file()
        }
    }

    ready_model = any(x.get("valid") for x in models)
    ready_dataset = any(x.get("ready") for x in datasets)

    required_packages = all(
        packages.get(name, False)
        for name in (
            "torch", "transformers", "peft",
            "accelerate", "datasets"
        )
    )

    report["p6_preflight"] = {
        "gpu_ready": gpu["available"],
        "packages_ready": required_packages,
        "model_ready": ready_model,
        "dataset_ready": ready_dataset,
        "training_ready": (
            gpu["available"]
            and required_packages
            and ready_model
            and ready_dataset
        )
    }

    report_path = ROOT / "artifacts" / "cognitive_rsi_preflight.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\nREPORT:", report_path)
    print(
        "\nP6 TRAINING READY:",
        report["p6_preflight"]["training_ready"]
    )

if __name__ == "__main__":
    main()
