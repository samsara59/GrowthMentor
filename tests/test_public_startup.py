"""Self-contained public checks. Never open or copy a personal workspace."""
import json
from pathlib import Path
import shutil

import pytest

from scripts import init_public_workspace as bootstrap
from app.desktop.gm61_page_data import list_pages, load_entity, load_page


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    spec = Path("app/desktop/gm61_native20_specs.json")
    (root / spec).parent.mkdir(parents=True)
    shutil.copyfile(bootstrap.ROOT / spec, root / spec)
    monkeypatch.setattr(bootstrap, "ROOT", root)
    for key in ("GM_DATA_DIR", "GM_CONFIG_DIR", "GM_PROJECT_ROOT", "GROWTHMENTOR_ENGINE_DB"):
        monkeypatch.delenv(key, raising=False)
    return root


def test_empty_desktop(workspace):
    bootstrap.initialize()
    pages = list_pages(workspace)
    assert len({page["page_id"] for page in pages}) == 61
    for page in pages:
        model = load_page(workspace, page["page_id"])
        assert not model["autofill_authoritative_records"]
        assert all(not section["rows"] for section in model["sections"].values())


def test_empty_entities(workspace):
    bootstrap.initialize()
    index = json.loads((workspace / "data/gm61/page_index.json").read_text("utf-8"))
    assert len(index["entity_types"]) == 27
    for kind in index["entity_types"]:
        assert not load_entity(workspace, kind)["rows"]


def test_restart_preserves_local_files(workspace):
    bootstrap.initialize()
    registry = workspace / "config/superagent_projects.json"
    engine = workspace / "data/superagent_engine.db"
    registry.write_text("{}", encoding="utf-8")
    engine.write_bytes(b"existing")
    bootstrap.initialize()
    assert registry.read_text("utf-8") == "{}"
    assert engine.read_bytes() == b"existing"


def test_incomplete_import_is_preserved(workspace):
    folder = workspace / "data/gm61"
    folder.mkdir(parents=True)
    original = folder / "incomplete"
    original.write_bytes(b"pending")
    with pytest.raises(FileExistsError):
        bootstrap.initialize()
    assert original.read_bytes() == b"pending"
    assert not (folder / "page_index.json").exists()
