"""P2 验收：切镜头 + 转写 → shots.json。引用 fixtures/EXPECTED.md。"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import jsonschema
import pytest

from src.analyze.pipeline import run
from src.util.ffmpeg import find_ffmpeg, find_ffprobe

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT
SHOTS_PATH = DATA / "shots.json"
LOG_PATH = DATA / "analyze_log.json"
EXPECTED_MD = ROOT / "fixtures" / "EXPECTED.md"
SCHEMA = ROOT / "docs" / "schema" / "shots.schema.json"

SPEECH_SIDS = {"S1a", "S1b", "S2a", "S3", "S4", "S5"}
SILENT_SIDS = {"S2b", "S6"}


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe（tools/ffmpeg 与 PATH 皆无）",
)


@pytest.fixture(scope="module")
def shots_doc() -> dict:
    if not (DATA / "sources.json").is_file():
        pytest.skip("缺少 P1 产物 data/.../sources.json")
    # 跑一次 analyze（tagger off）
    return run(PROJECT, tagger="off")


def test_expected_md_exists_and_referenced(shots_doc: dict):
    assert EXPECTED_MD.is_file()
    log = json.loads(LOG_PATH.read_text(encoding="utf-8"))
    assert log.get("expected_ref") == "fixtures/EXPECTED.md"
    # 切点对照：EXPECTED 说内部无额外切点
    for row in log["cut_comparison"]:
        assert row["expected_internal_cuts"] == 0
        # 纯色常驻文字：实际内部切点应为 0（容差：允许偶发，但 fixture 应稳定为 0）
        assert row["actual_internal_cuts"] == 0, (
            f"{row['sid']} 不应因常驻文字产生内部切点: {row['intervals']}"
        )


def test_each_shot_has_required_fields_and_keyframe(shots_doc: dict):
    by_sid = {s["sid"]: s for s in shots_doc["sources"]}
    assert shots_doc["shots"], "应至少有镜头"
    for sh in shots_doc["shots"]:
        assert sh["shot_id"]
        assert sh["sid"] in by_sid
        assert by_sid[sh["sid"]]["contributed_by"]
        assert sh["end"] > sh["start"]
        kf = ROOT / sh["keyframe"]
        assert kf.is_file(), sh["keyframe"]
        # 不得把贡献者默认为出镜
        assert sh["tags"]["who"] == []


def test_schema_validate_shots_json(shots_doc: dict):
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    # 从磁盘再读一遍（与落盘一致）
    doc = json.loads(SHOTS_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(doc, schema)


def test_speech_shots_have_asr_text(shots_doc: dict):
    for sh in shots_doc["shots"]:
        if sh["sid"] not in SPEECH_SIDS:
            continue
        assert (sh["asr"].get("text") or "").strip(), (
            f"{sh['shot_id']} 有中文语音时段，asr.text 应非空"
        )


def test_silent_shots_asr_empty_no_error(shots_doc: dict):
    for sh in shots_doc["shots"]:
        if sh["sid"] not in SILENT_SIDS:
            continue
        assert (sh["asr"].get("text") or "").strip() == ""


def test_boundaries_stable_across_two_runs(shots_doc: dict):
    """连续跑两次，边界差绝对值中位数 ≤0.1s。"""
    first = {(sh["shot_id"]): (sh["start"], sh["end"]) for sh in shots_doc["shots"]}
    second_doc = run(PROJECT, tagger="off")
    diffs: list[float] = []
    for sh in second_doc["shots"]:
        a, b = first[sh["shot_id"]]
        diffs.append(abs(sh["start"] - a))
        diffs.append(abs(sh["end"] - b))
    assert diffs, "无边界可比较"
    med = statistics.median(diffs)
    assert med <= 0.1, f"边界差中位数 {med} > 0.1"
