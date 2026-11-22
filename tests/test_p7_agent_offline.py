"""P7 验收：离线 Agent + NLP 规则桩。禁止偏好学习；无「识别出镜」工具。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import pytest

from src.edit.nlp import NlpError, run_nlp, text_to_patch
from src.edit.patch import PatchError, apply_patch
from src.edit.store import load_timeline, preview
from src.plan.agent import agent_storyboard, run_plan_agent
from src.plan.tools import TOOL_NAMES

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT
SCHEMA = json.loads(
    (ROOT / "docs" / "schema" / "timeline.schema.json").read_text(encoding="utf-8")
)


def _shots() -> dict:
    return json.loads((DATA / "shots.json").read_text(encoding="utf-8"))


def _cast() -> list[dict]:
    return json.loads((ROOT / "fixtures" / "cast.json").read_text(encoding="utf-8"))["cast"]


def _ensure_rev1() -> None:
    src = DATA / "versions" / "rev1.json"
    if not src.is_file():
        cur = DATA / "timeline_rev1.json"
        assert cur.is_file()
        (DATA / "versions").mkdir(parents=True, exist_ok=True)
        shutil.copy2(cur, src)
    for p in DATA.glob("timeline_rev*.json"):
        n = int(p.stem.replace("timeline_rev", ""))
        if n > 1:
            p.unlink()
    shutil.copy2(src, DATA / "timeline_rev1.json")


@pytest.fixture
def rev1_current():
    _ensure_rev1()
    yield
    _ensure_rev1()


def test_tool_whitelist_no_face_tool():
    assert "list_shots" in TOOL_NAMES
    assert "propose_timeline" in TOOL_NAMES
    assert "draft_narration" in TOOL_NAMES
    for banned in ("recognize_faces", "detect_who", "identify_appearance", "shell", "rm"):
        assert banned not in TOOL_NAMES


def test_agent_offline_valid_timeline():
    doc = agent_storyboard(
        _shots(),
        theme="graduation",
        cast=_cast(),
        project_id=PROJECT,
        prefer_online=False,
    )
    jsonschema.validate(doc, SCHEMA)
    assert doc["engine"] in ("agent", "rules_fallback")
    # 有镜头的贡献者均 >0
    cov = {r["person_id"]: r["contributed_seconds"] for r in doc["coverage"]["coverage"]}
    for pid in ("PersonA", "PersonB", "PersonC", "PersonD", "PersonE", "PersonF"):
        assert cov.get(pid, 0) > 0
    for clip in doc["timeline"]["video"]:
        assert "why" in clip and clip["why"].get("based_on")


def test_agent_anchors_semi_auto():
    anchors = ["S1a#01", "S2a#01", "S3#01"]
    doc = agent_storyboard(
        _shots(),
        theme="graduation",
        cast=_cast(),
        project_id=PROJECT,
        anchors=anchors,
        prefer_online=False,
    )
    jsonschema.validate(doc, SCHEMA)
    assert doc.get("anchors") == anchors
    shot_ids = [c["shot_id"] for c in doc["timeline"]["video"]]
    for a in anchors:
        assert a in shot_ids
    # 覆盖仍在
    cov = {r["person_id"]: r["contributed_seconds"] for r in doc["coverage"]["coverage"]}
    assert cov["PersonE"] > 0 and cov["PersonF"] > 0


def test_schema_invalid_falls_back_to_rules():
    """注入非法 Schema 提案（超过重试）→ rules_fallback，仍合法。"""
    doc = agent_storyboard(
        _shots(),
        theme="graduation",
        cast=_cast(),
        project_id=PROJECT,
        inject_invalid=3,  # 3 次全非法 → fallback
        prefer_online=False,
    )
    assert doc["engine"] == "rules_fallback"
    jsonschema.validate(doc, SCHEMA)
    assert any("fallback" in w.lower() or "回退" in w for w in doc.get("warnings") or [])


def test_nlp_trim_first_clip(rev1_current):
    patch = text_to_patch(PROJECT, "把第一段剪短到三秒")
    assert patch["ops"][0]["op"] == "trim_clip"
    assert patch["ops"][0]["target_id"] == "c1"
    assert abs(float(patch["ops"][0]["out"]) - float(patch["ops"][0]["in"]) - 3.0) < 1e-6
    result = preview(PROJECT, patch)
    assert "c1" in result["dirty_clip_ids"]
    assert result["delta_seconds"] == -2.0  # 原 5s → 3s


def test_nlp_forbid_drop_person_e(rev1_current):
    """不要剪掉 PersonE → forbid_drop 约束；应用后贡献仍 >0。"""
    result = run_nlp(PROJECT, "不要剪掉 PersonE", confirm=True)
    patch = result["patch"]
    assert "PersonE" in (patch.get("constraints") or {}).get("forbid_drop", [])
    op_forbid = (patch["ops"][0].get("constraints") or {}).get("forbid_drop") or []
    assert "PersonE" in op_forbid
    tl = load_timeline(PROJECT)
    cov = {r["person_id"]: r["contributed_seconds"] for r in tl["coverage"]["coverage"]}
    assert cov["PersonE"] > 0

    # 约束生效：带同一 forbid 的删 PersonE 段应被拒绝
    # 找 PersonE 的 clip
    shots = _shots()
    sources = {s["sid"]: s for s in shots["sources"]}
    shot_by = {s["shot_id"]: s for s in shots["shots"]}
    e_clip = None
    for c in tl["timeline"]["video"]:
        sh = shot_by[c["shot_id"]]
        if sources[sh["sid"]]["contributed_by"] == "PersonE":
            e_clip = c["clip_id"]
            break
    assert e_clip
    bad = {
        "version": 2,
        "ops": [
            {
                "op": "delete_clip",
                "target_id": e_clip,
                "target_kind": "clip",
                "constraints": {"forbid_drop": ["PersonE"]},
            }
        ],
    }
    with pytest.raises(PatchError, match="forbid_drop"):
        apply_patch(tl, bad, shots, opts={"cast_ids": [c["person_id"] for c in _cast()]})


def test_nlp_reject_unknown_person(rev1_current):
    with pytest.raises(NlpError, match="不存在"):
        text_to_patch(PROJECT, "不要剪掉 PersonZ")


def test_nlp_reject_unknown_shot(rev1_current):
    with pytest.raises(NlpError, match="不存在"):
        text_to_patch(PROJECT, "删除 S9#99")


def test_nlp_set_narration_and_delete(rev1_current):
    p1 = text_to_patch(PROJECT, "把第一段旁白改成：我们毕业了")
    assert p1["ops"][0]["op"] == "set_narration"
    assert "毕业" in p1["ops"][0]["text"]

    p2 = text_to_patch(PROJECT, "删除第三段")
    assert p2["ops"][0]["op"] == "delete_clip"
    assert p2["ops"][0]["target_id"] == "c3"


def test_nlp_add_clip_for_person(rev1_current):
    patch = text_to_patch(PROJECT, "给 PersonD 补一段")
    assert patch["ops"][0]["op"] == "replace_shot"
    assert patch["ops"][0]["shot_id"].startswith("S4")


def test_cli_agent_anchors_smoke():
    result = run_plan_agent(
        PROJECT, anchors=["S1a#01", "S2a#01", "S3#01"]
    )
    assert result["engine"] in ("agent", "rules_fallback")
    assert result["clips"] >= 3
    path = Path(result["timeline"])
    assert path.is_file()
    doc = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.validate(doc, SCHEMA)
