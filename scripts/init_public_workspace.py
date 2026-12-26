"""Create only missing, empty desktop layout files in a new source checkout."""

import json
from pathlib import Path

from app.core.paths import get_data_dir

ROOT = Path(__file__).resolve().parents[1]


def _write_once(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as out:
            json.dump(value, out, ensure_ascii=False, indent=2)
    except FileExistsError:
        pass


def initialize():
    data = get_data_dir(root=ROOT)
    folder = ROOT / "data" / "gm61"
    _write_once(
        ROOT / "config" / "superagent_projects.json",
        dict(
            schema_version=1,
            projects=[
                dict(id="growthmentor", name="GrowthMentor-Agent", role="cognition", path="."),
                dict(
                    id="scholar_rsi",
                    name="ScholarRSI-Agent",
                    role="practice",
                    path="external/ScholarRSI-Agent",
                    path_env="SCHOLAR_RSI_ROOT",
                    project_type="research",
                    integration="scholar_rsi_readonly",
                ),
            ],
        ),
    )
    if (folder / "page_index.json").exists():
        return
    # Do not combine a local archive or an incomplete user import with empty templates.
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError("检测到已有工作区，请从原备份恢复缺失的页面索引。")
    spec = json.loads((ROOT / "app/desktop/gm61_native20_specs.json").read_text("utf-8"))
    home = dict(
        page_id="personal_control.overview",
        title="个人总控",
        workspace="personal_control",
        visualization_type="growth_flywheel_dashboard",
        record_counts=dict.fromkeys(
            (
                "project",
                "goal",
                "work_item",
                "event",
                "feedback",
                "reflection",
                "agent",
                "skill",
                "rsi_cycle",
            ),
            0,
        ),
    )
    pages = [home, *spec["pages"].values()]
    kinds = sorted({k for page in pages for k in page["record_counts"]})
    groups = {}
    for page in pages:
        pid = page["page_id"]
        fields = list(page["record_counts"])
        page.update(
            snapshot_status="NOT_CONNECTED",
            canonical_status="NOT_CONNECTED",
            unconnected_entities=fields,
        )
        groups.setdefault(page["workspace"], []).append(
            dict(page_id=pid, title=page["title"], requires=fields)
        )
        model = dict(
            page,
            schema="GrowthMentor.PageViewData.v1",
            canonical_contract="GrowthMentor_DataContract_V1.0.0",
            provider_status="NOT_CONNECTED",
            status_explanation="请接入本机资料。",
            primary_view={},
            actions_allowed=["read", "open_source"],
            autofill_authoritative_records=False,
            missing_canonical_entities=fields,
            dependencies=[
                dict(
                    entity_type=k,
                    canonical_provider_status="NOT_CONNECTED",
                    derived_records_available=0,
                )
                for k in fields
            ],
            sections={
                k: dict(status="NOT_CONNECTED", rows=[], count=0, source_refs=[]) for k in fields
            },
        )
        _write_once(folder / "pages" / (pid + ".json"), model)
    for kind in kinds:
        _write_once(
            folder / "entities" / (kind + ".json"),
            dict(
                schema="GrowthMentor.EntityReadProjection.v1",
                entity_type=kind,
                canonical_authority="local",
                source_state="NOT_CONNECTED",
                rows=[],
                gap="",
            ),
        )
    _write_once(
        folder / "contract.json",
        dict(contract_version="1.0.0", workspaces=groups, page_count=len(pages)),
    )
    data.mkdir(parents=True, exist_ok=True)
    engine = data / "superagent_engine.db"
    if not engine.exists():
        engine.touch(exist_ok=False)
    _write_once(
        folder / "page_index.json",
        dict(
            schema="GrowthMentor.61PageDataIndex.v1",
            contract_version="1.0.0",
            page_count=len(pages),
            entity_types=kinds,
            pages=pages,
            entity_counts=dict.fromkeys(kinds, 0),
            source_files=[],
            chat_record_count=0,
            official_chat_export_complete=False,
            full_account_chat_history_available=False,
            independent_validation=False,
        ),
    )


if __name__ == "__main__":
    initialize()
