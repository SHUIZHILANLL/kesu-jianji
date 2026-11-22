"""P6 验收：局部重渲复用未改中间文件；与全量帧数对照。禁止耗时阈值断言。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.edit.store import apply, load_patch, rollback
from src.render.pipeline import probe_frames, render
from src.util.ffmpeg import find_ffmpeg, find_ffprobe, require_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe",
)


@pytest.fixture(scope="module")
def partial_vs_full() -> dict:
    """rev1 全量 → trim → rev2 局部 → rev2 全量对照。"""
    # 回到 rev1；清空中间缓存，避免历史 trim 结果污染「必重渲」断言
    v1 = DATA / "versions" / "rev1.json"
    if not v1.is_file():
        src = DATA / "timeline_rev1.json"
        assert src.is_file(), "缺少 timeline_rev1"
        (DATA / "versions").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, v1)
    for p in DATA.glob("timeline_rev*.json"):
        n = int(p.stem.replace("timeline_rev", ""))
        if n > 1:
            p.unlink()
    shutil.copy2(v1, DATA / "timeline_rev1.json")
    cache = DATA / "render_cache"
    if cache.is_dir():
        shutil.rmtree(cache)

    log1 = render(PROJECT, rev=1, mode="full")
    # 记录 rev1 缓存里各 clip 的 hash 路径
    hashes_before = {
        c["clip_id"]: (c["content_hash"], c["path"])
        for c in log1["clips"]
        if c["clip_id"] != "end_card"
    }

    apply(PROJECT, load_patch(ROOT / "fixtures" / "patches" / "trim_c1.json"))
    assert (DATA / "timeline_rev2.json").is_file()

    log_partial = render(PROJECT, rev=2, mode="partial")
    log_full = render(
        PROJECT,
        rev=2,
        mode="full",
        out_path=DATA / "out" / "rev2_full.mp4",
    )

    return {
        "log1": log1,
        "log_partial": log_partial,
        "log_full": log_full,
        "hashes_before": hashes_before,
    }


def test_partial_reuses_unchanged_clips(partial_vs_full: dict):
    log_p = partial_vs_full["log_partial"]
    assert log_p["mode"] == "partial"
    assert "peak_rss_mb" in log_p["totals"]
    assert log_p["totals"]["reused"] >= 1

    # c1 被 trim，应重渲；其他 clip_id 若 in/out 未变，hash 应与 rev1 相同且 cache_hit
    by = {c["clip_id"]: c for c in log_p["clips"]}
    assert by["c1"]["rendered"] is True
    assert by["c1"]["cache_hit"] is False

    before = partial_vs_full["hashes_before"]
    reused_same_hash = 0
    for cid, (h, path) in before.items():
        if cid == "c1":
            continue
        if cid not in by:
            continue
        if by[cid]["content_hash"] == h and by[cid]["cache_hit"]:
            reused_same_hash += 1
            # 路径中的哈希不变
            assert h in by[cid]["path"]
    assert reused_same_hash >= 1


def test_partial_and_full_frame_budget(partial_vs_full: dict):
    _, fp = require_ffmpeg()
    log_p = partial_vs_full["log_partial"]
    log_f = partial_vs_full["log_full"]
    frames_p = log_p["output"]["frames"]
    frames_f = log_f["output"]["frames"]
    n = log_p["totals"]["clips"]
    # 总误差 ≤ clip 数 × 1 帧
    assert abs(frames_p - frames_f) <= n

    # 也直接 probe 文件
    p_path = ROOT / log_p["output"]["path"]
    f_path = ROOT / log_f["output"]["path"]
    assert abs(probe_frames(fp, p_path) - probe_frames(fp, f_path)) <= n


def test_render_log_has_required_fields(partial_vs_full: dict):
    for key in ("log1", "log_partial", "log_full"):
        log = partial_vs_full[key]
        assert "rev" in log and "mode" in log and "renderer_version" in log
        assert "environment" in log
        assert "ffmpeg_version" in log["environment"]
        assert "os" in log["environment"] and "python" in log["environment"]
        for c in log["clips"]:
            assert "rendered" in c and "cache_hit" in c and "ms" in c and "bytes" in c
        t = log["totals"]
        assert {"clips", "rendered", "reused", "ms", "peak_rss_mb"} <= set(t)
        o = log["output"]
        assert {"path", "bytes", "bitrate_kbps", "duration", "frames"} <= set(o)
        # 禁止把耗时当硬阈值：此处只检查有记录
        assert isinstance(t["ms"], int) and t["ms"] >= 0


def test_timings_recorded_not_asserted_faster(partial_vs_full: dict):
    """报告用：记录两次耗时；不要求 partial < full。"""
    ms_p = partial_vs_full["log_partial"]["totals"]["ms"]
    ms_f = partial_vs_full["log_full"]["totals"]["ms"]
    assert ms_p >= 0 and ms_f >= 0
    # 故意不写 assert ms_p < ms_f
