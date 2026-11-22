"""P5 验收：补丁 / coverage_diff 预告 / 回滚。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.edit.patch import PatchError, apply_patch, normalize_timeline_for_compare
from src.edit.store import apply, load_patch, load_timeline, preview, rollback

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT
PATCHES = ROOT / "fixtures" / "patches"


def _rev1() -> dict:
    # 优先 versions，否则 timeline_rev1
    for p in (DATA / "versions" / "rev1.json", DATA / "timeline_rev1.json"):
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    pytest.skip("缺少 timeline rev1")


def _shots() -> dict:
    return json.loads((DATA / "shots.json").read_text(encoding="utf-8"))


def _cast_ids() -> list[str]:
    return [
        c["person_id"]
        for c in json.loads((ROOT / "fixtures" / "cast.json").read_text(encoding="utf-8"))[
            "cast"
        ]
    ]


@pytest.fixture
def ensure_rev1_current():
    """每个会改盘的测试前后回到 rev1。"""
    src = DATA / "versions" / "rev1.json"
    if not src.is_file():
        # 从现有 timeline 备份
        cur = DATA / "timeline_rev1.json"
        if not cur.is_file():
            pytest.skip("无 rev1")
        (DATA / "versions").mkdir(parents=True, exist_ok=True)
        shutil.copy2(cur, src)
    # 清理更高 rev
    for p in DATA.glob("timeline_rev*.json"):
        n = int(p.stem.replace("timeline_rev", ""))
        if n > 1:
            p.unlink()
    shutil.copy2(src, DATA / "timeline_rev1.json")
    yield
    for p in DATA.glob("timeline_rev*.json"):
        n = int(p.stem.replace("timeline_rev", ""))
        if n > 1:
            p.unlink()
    shutil.copy2(src, DATA / "timeline_rev1.json")


def test_drop_personC_only_clip_lists_dropped_contributor():
    """用例 A：删除 PersonC 仅有的一段。"""
    tl = _rev1()
    patch = load_patch(PATCHES / "drop_personC.json")
    result = apply_patch(tl, patch, _shots(), opts={"cast_ids": _cast_ids()})
    assert "c3" in result["dirty_clip_ids"]
    assert "n3" in result["dirty_narration_ids"]
    assert result["delta_seconds"] == -5.0
    assert "PersonC" in result["dropped_contributors"]
    assert "PersonC" in result["dropped_appearances"]  # stub 有 who
    row = next(r for r in result["coverage_diff"] if r["person_id"] == "PersonC")
    assert row["contributed_before"] == 5.0
    assert row["contributed_after"] == 0.0
    assert "PersonC" in result["preview_text"]
    assert "贡献" in result["preview_text"]
    # 禁止旧字段
    assert "screen_time_diff" not in result
    assert "dropped_people" not in result


def test_drop_one_of_personA_two_clips_not_dropped():
    """用例 B：删除 PersonA 两段中的一段，不得进入 dropped_contributors。"""
    tl = _rev1()
    patch = load_patch(PATCHES / "drop_personA_one.json")
    result = apply_patch(tl, patch, _shots(), opts={"cast_ids": _cast_ids()})
    assert "c7" in result["dirty_clip_ids"]
    assert "PersonA" not in result["dropped_contributors"]
    row = next(r for r in result["coverage_diff"] if r["person_id"] == "PersonA")
    assert row["contributed_after"] > 0
    assert row["contributed_before"] == 9.0
    assert row["contributed_after"] == 5.0


def test_trim_c1_fixed_delta(ensure_rev1_current):
    tl = _rev1()
    patch = load_patch(PATCHES / "trim_c1.json")
    result = apply_patch(tl, patch, _shots(), opts={"cast_ids": _cast_ids()})
    assert result["dirty_clip_ids"] == ["c1"]
    assert result["delta_seconds"] == -2.0
    row = next(r for r in result["coverage_diff"] if r["person_id"] == "PersonA")
    assert row["contributed_before"] == 9.0
    assert row["contributed_after"] == 7.0


def test_oob_patch_raises_no_partial():
    tl = _rev1()
    before = json.dumps(normalize_timeline_for_compare(tl), sort_keys=True)
    patch = load_patch(PATCHES / "trim_c1_oob.json")
    with pytest.raises(PatchError):
        apply_patch(tl, patch, _shots(), opts={"cast_ids": _cast_ids()})
    after = json.dumps(normalize_timeline_for_compare(tl), sort_keys=True)
    assert before == after


def test_forbid_drop_rejects(ensure_rev1_current):
    tl = _rev1()
    patch = load_patch(PATCHES / "trim_c1_forbid_drop.json")
    with pytest.raises(PatchError, match="forbid_drop"):
        apply_patch(tl, patch, _shots(), opts={"cast_ids": _cast_ids()})


def test_apply_and_rollback_restores(ensure_rev1_current):
    """apply trim → rollback 到 rev1，规范化 JSON 一致（忽略 coverage）。"""
    before = normalize_timeline_for_compare(load_timeline(PROJECT, rev=1))
    patch = load_patch(PATCHES / "trim_c1.json")
    applied = apply(PROJECT, patch)
    assert applied["rev"] == 2
    assert (DATA / "timeline_rev2.json").is_file()

    rolled = rollback(PROJECT, to_rev=1)
    assert rolled["rev"] == 1
    assert not (DATA / "timeline_rev2.json").is_file()
    restored = normalize_timeline_for_compare(rolled["timeline"])
    assert restored == before


def test_cli_forbid_drop_nonzero_and_rev_unchanged(ensure_rev1_current):
    import subprocess

    before = (DATA / "timeline_rev1.json").read_text(encoding="utf-8")
    r = subprocess.run(
        [
            "python",
            "-m",
            "src.edit",
            "apply",
            "--project",
            PROJECT,
            "--patch",
            "fixtures/patches/trim_c1_forbid_drop.json",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0
    assert (DATA / "timeline_rev1.json").read_text(encoding="utf-8") == before
    assert not (DATA / "timeline_rev2.json").exists()


def test_cli_oob_nonzero(ensure_rev1_current):
    import subprocess

    before = (DATA / "timeline_rev1.json").read_text(encoding="utf-8")
    r = subprocess.run(
        [
            "python",
            "-m",
            "src.edit",
            "apply",
            "--project",
            PROJECT,
            "--patch",
            "fixtures/patches/trim_c1_oob.json",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0
    assert (DATA / "timeline_rev1.json").read_text(encoding="utf-8") == before


def test_reorder_and_set_narration():
    tl = _rev1()
    clips = [c["clip_id"] for c in tl["timeline"]["video"]]
    new_order = list(reversed(clips))
    patch = {
        "version": 2,
        "ops": [
            {"op": "reorder", "clip_ids": new_order},
            {
                "op": "set_narration",
                "target_id": "c1",
                "target_kind": "clip",
                "text": "改写旁白",
            },
        ],
    }
    result = apply_patch(tl, patch, _shots(), opts={"cast_ids": _cast_ids()})
    assert [c["clip_id"] for c in result["timeline"]["timeline"]["video"]] == new_order
    narr = next(
        n for n in result["timeline"]["timeline"]["narration"] if n["at"] == "c1"
    )
    assert narr["text"] == "改写旁白"
    assert "n1" in result["dirty_narration_ids"]
