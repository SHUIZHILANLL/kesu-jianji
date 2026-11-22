"""在 540p 代理上做镜头切分（PySceneDetect detect-adaptive）。

规则（写进报告）：
1. 代理上 AdaptiveDetector；起止为源时间基秒数（与 work 同源）。
2. 镜头 >12 秒且内部有 ASR 句末停顿 → 在停顿处再切。
3. 若视频 duration >15 秒却切出 <2 镜 → 用 8–12 秒滑窗补切（默认步长 10s）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Interval:
    start: float
    end: float


def detect_adaptive_cuts(proxy_path: Path, duration: float) -> list[Interval]:
    """PySceneDetect AdaptiveDetector → 镜头区间 [start, end)。至少一整段。"""
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import AdaptiveDetector

    video = open_video(str(proxy_path))
    manager = SceneManager()
    # adaptive：纯色常驻文字不应制造额外切点（EXPECTED）
    manager.add_detector(AdaptiveDetector())
    manager.detect_scenes(video)
    scene_list = manager.get_scene_list()

    if not scene_list:
        return [Interval(0.0, float(duration))]

    intervals: list[Interval] = []
    for start_tc, end_tc in scene_list:
        s = float(start_tc.get_seconds())
        e = float(end_tc.get_seconds())
        if e > s:
            intervals.append(Interval(s, min(e, float(duration))))
    if not intervals:
        return [Interval(0.0, float(duration))]
    # 对齐到 [0, duration]
    if intervals[0].start > 0.05:
        intervals.insert(0, Interval(0.0, intervals[0].start))
    if intervals[-1].end < duration - 0.05:
        intervals.append(Interval(intervals[-1].end, float(duration)))
    return _merge_tiny(intervals, min_len=0.2)


def _merge_tiny(intervals: list[Interval], min_len: float) -> list[Interval]:
    if not intervals:
        return intervals
    out: list[Interval] = [intervals[0]]
    for iv in intervals[1:]:
        prev = out[-1]
        if iv.end - iv.start < min_len or prev.end - prev.start < min_len:
            out[-1] = Interval(prev.start, iv.end)
        else:
            out.append(iv)
    return out


def split_on_asr_pauses(
    intervals: list[Interval],
    asr_segments: list[dict],
    *,
    max_shot_sec: float = 12.0,
    min_pause_gap: float = 0.35,
) -> list[Interval]:
    """镜头 >12s 且内部有 ASR 句末停顿则再切。

    停顿定义：相邻 ASR 句 end→next.start 间隙 ≥ min_pause_gap，且落点在镜头内部。
    """
    result: list[Interval] = []
    for iv in intervals:
        if iv.end - iv.start <= max_shot_sec:
            result.append(iv)
            continue
        # 收集镜头内的句末时间作为候选切点
        ends = sorted(
            float(seg["end"])
            for seg in asr_segments
            if iv.start + 0.5 < float(seg["end"]) < iv.end - 0.5
        )
        # 也看句间空隙
        cuts: list[float] = []
        segs_in = [
            seg
            for seg in asr_segments
            if float(seg["end"]) > iv.start and float(seg["start"]) < iv.end
        ]
        segs_in.sort(key=lambda s: float(s["start"]))
        for a, b in zip(segs_in, segs_in[1:]):
            gap = float(b["start"]) - float(a["end"])
            mid = float(a["end"])
            if gap >= min_pause_gap and iv.start + 0.5 < mid < iv.end - 0.5:
                cuts.append(mid)
        if not cuts and ends:
            # 无明确间隙时，在 >12s 处用句末切
            for e in ends:
                if e - iv.start > max_shot_sec * 0.5:
                    cuts.append(e)
                    break
        if not cuts:
            result.append(iv)
            continue
        points = [iv.start] + sorted(set(cuts)) + [iv.end]
        for i in range(len(points) - 1):
            if points[i + 1] - points[i] >= 0.2:
                result.append(Interval(points[i], points[i + 1]))
    return result


def sliding_window_fill(
    intervals: list[Interval],
    duration: float,
    *,
    min_duration_for_rule: float = 15.0,
    window: float = 10.0,
    window_min: float = 8.0,
    window_max: float = 12.0,
) -> list[Interval]:
    """视频 >15s 却切出 <2 镜 → 8–12 秒滑窗补切（默认 10s）。"""
    if duration <= min_duration_for_rule:
        return intervals
    if len(intervals) >= 2:
        return intervals
    win = max(window_min, min(window_max, window))
    out: list[Interval] = []
    t = 0.0
    while t < duration - 0.2:
        end = min(t + win, duration)
        out.append(Interval(t, end))
        if end >= duration:
            break
        t = end
    return out or [Interval(0.0, float(duration))]


def cut_source(
    proxy_path: Path,
    duration: float,
    asr_segments: list[dict] | None = None,
) -> list[Interval]:
    """完整切镜流水线（代理 → 停顿补切 → 滑窗兜底）。"""
    intervals = detect_adaptive_cuts(proxy_path, duration)
    if asr_segments:
        intervals = split_on_asr_pauses(intervals, asr_segments)
    intervals = sliding_window_fill(intervals, duration)
    return intervals
