from __future__ import annotations
import argparse, json
from pathlib import Path
from .ledger import KernelLedger
from .evolution import RSIExperimentEngine

def main(argv=None):
    parser=argparse.ArgumentParser(description="Personal Superagent P4 RSI Evolution Engine")
    parser.add_argument("--data-dir",default=str(Path(__file__).resolve().parents[2]/"data"/"kernel_diagnostics"))
    parser.add_argument("command",choices=["status"])
    parser.add_argument("--target",default=None)
    args=parser.parse_args(argv)
    engine=RSIExperimentEngine(KernelLedger(Path(args.data_dir)/"superagent_kernel.db"))
    result={"ok":True,"data_dir":str(Path(args.data_dir).resolve()),
            "engine":"ready","active_version":engine.store.active_version(args.target) if args.target else None,
            "write_mode":"kernel_schema_initialization_only_no_artifact_or_version_changes",
            "autonomous_source_code_write":False,"autonomous_weight_deploy":False,
            "human_approval_required":True}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
