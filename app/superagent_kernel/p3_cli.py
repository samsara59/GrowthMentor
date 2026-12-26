from __future__ import annotations
import argparse, json
from pathlib import Path
from .knowledge_hub import PersonalKnowledgeHub

def main(argv=None):
    parser = argparse.ArgumentParser(description="Personal Superagent P3 knowledge source diagnostics")
    parser.add_argument("--project-root", default=str(Path(__file__).resolve().parents[2]))
    args = parser.parse_args(argv)
    hub = PersonalKnowledgeHub(args.project_root)
    result = {
        "ok": True,
        "project_root": str(Path(args.project_root).resolve()),
        "sources": {
            "personal_memory": "read_through_existing_user_memory_store",
            "approved_evidence": "data/superagent_evidence.db",
            "cross_project_patterns": "data/superagent_experience.db",
            "knowledge_rag": "not_configured_until_existing_retriever_is_injected",
        },
        "evidence_database_exists": (Path(args.project_root) / "data" / "superagent_evidence.db").is_file(),
        "cross_project_database_exists": (Path(args.project_root) / "data" / "superagent_experience.db").is_file(),
        "write_operations_on_check": False,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
