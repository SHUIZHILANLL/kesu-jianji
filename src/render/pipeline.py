"""渲染（P4 全量 / P6 局部）：work 取材 → 内容哈希中间文件 → concat → 说明卡。

局部路径禁用 xfade。耗时 / RSS 只记录，不作测试阈值。
中间文件名：{clip_id}_{content_hash}.mp4
content_hash = sha256(source_sha256[:8] + shot_id + in + out + target + renderer_version)[:16]
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Literal

import jsonschema

from src.plan.coverage import compute_coverage
from src.util.ffmpeg import require_ffmpeg

ROOT = Path(__file__).resolve().parents[2]
TIMELINE_SCHEMA = ROOT / "docs" / "schema" / "timeline.schema.json"
RENDERER_VERSION = "p6-1"
X264_PARAMS = "keyint=30:min-keyint=30:scenecut=0:repeat-headers=1"

RenderMode = Literal["full", "partial"]


def _project_dir(project_id: str) -> Path:
    return ROOT / "data" / project_id


def ensure_cjk_font() -> str:
    dest = ROOT / "tools" / "fonts" / "cjk.ttf"
    if dest.is_file():
        return "tools/fonts/cjk.ttf"
    dest_ttc = ROOT / "tools" / "fonts" / "cjk.ttc"
    if dest_ttc.is_file():
        return "tools/fonts/cjk.ttc"
    for cand in (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
        ROOT / "tools" / "fonts" / "arial.ttf",
    ):
        if cand.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            target = dest if cand.suffix.lower() == ".ttf" else dest_ttc
            shutil.copy2(cand, target)
            return f"tools/fonts/{target.name}"
    return "tools/fonts/arial.ttf"


def validate_timeline(doc: dict[str, Any]) -> None:
    schema = json.loads(TIMELINE_SCHEMA.read_text(encoding="utf-8"))
    jsonschema.validate(doc, schema)


def _vf_target(w: int = 1920, h: int = 1080, fps: int = 30) -> str:
    return (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p"
    )


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clip_content_hash(
    *,
    source_sha256: str,
    shot_id: str,
    inn: float,
    out: float,
    target: dict[str, Any],
) -> str:
    """hash(source_sha256[:8] + shot_id + in + out + target + renderer_version)。"""
    payload = "|".join(
        [
            source_sha256[:8],
            shot_id,
            f"{float(inn):.3f}",
            f"{float(out):.3f}",
            json.dumps(target, sort_keys=True, separators=(",", ":")),
            RENDERER_VERSION,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _peak_rss_mb() -> float | None:
    try:
        import resource  # type: ignore

        # Linux: ru_maxrss KB；mac: bytes
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return round(rss / (1024 * 1024), 2)
        return round(rss / 1024.0, 2)
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        GetCurrentProcess = ctypes.windll.kernel32.GetCurrentProcess
        GetProcessMemoryInfo = getattr(
            ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None
        )
        if GetProcessMemoryInfo is None:
            GetProcessMemoryInfo = ctypes.windll.psapi.GetProcessMemoryInfo
        GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        GetProcessMemoryInfo.restype = wintypes.BOOL
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        if GetProcessMemoryInfo(GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
    except Exception:  # noqa: BLE001
        return None
    return None


def _env_info(ffmpeg: str) -> dict[str, Any]:
    ver = ""
    try:
        out = subprocess.check_output([ffmpeg, "-version"], text=True, errors="replace")
        ver = out.splitlines()[0] if out else ""
    except Exception:  # noqa: BLE001
        ver = "unknown"
    return {
        "ffmpeg_version": ver,
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER"),
    }


def render_clip(
    ffmpeg: str,
    *,
    work: Path,
    inn: float,
    out: float,
    dest: Path,
    target: dict[str, Any],
) -> list[str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    w, h, fps = int(target["w"]), int(target["h"]), int(target["fps"])
    dur = out - inn
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-fflags",
        "+bitexact",
        "-flags",
        "+bitexact",
        "-ss",
        f"{inn:.3f}",
        "-i",
        str(work),
        "-t",
        f"{dur:.3f}",
        "-vf",
        _vf_target(w, h, fps),
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-x264-params",
        X264_PARAMS,
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-map_metadata",
        "-1",
        str(dest),
    ]
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if r.returncode != 0:
        cmd2 = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-fflags",
            "+bitexact",
            "-flags",
            "+bitexact",
            "-ss",
            f"{inn:.3f}",
            "-t",
            f"{dur:.3f}",
            "-i",
            str(work),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-vf",
            _vf_target(w, h, fps),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-x264-params",
            X264_PARAMS,
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
            "-map_metadata",
            "-1",
            str(dest),
        ]
        subprocess.run(cmd2, check=True, cwd=str(ROOT))
        return cmd2
    return cmd


def render_end_card(
    ffmpeg: str,
    *,
    dest: Path,
    rights: dict[str, Any],
    target: dict[str, Any],
    seconds: float = 3.0,
) -> list[str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    w, h, fps = int(target["w"]), int(target["h"]), int(target["fps"])
    contributors = "、".join(rights.get("contributors") or []) or "（见清单）"
    appeared = "、".join(rights.get("appeared_annotated") or []) or "（无标注）"
    narr = "、".join(rights.get("narration_ai") or []) or "（无）"
    sources = rights.get("sources")
    if isinstance(sources, list):
        sources = "；".join(sources)
    sources = sources or "fixture/自采"

    text_path = dest.with_suffix(".txt")
    text_path.write_text(
        "\n".join(
            [
                "可溯剪辑 · 说明",
                f"贡献者: {contributors}",
                f"已标注出镜: {appeared}",
                f"AI旁白: {narr}",
                f"素材: {sources}",
            ]
        ),
        encoding="utf-8",
    )
    text_rel = text_path.relative_to(ROOT).as_posix()
    font = ensure_cjk_font()
    vf = (
        f"scale={w}:{h},setsar=1,fps={fps},format=yuv420p,"
        f"drawtext=fontfile={font}:textfile={text_rel}:"
        f"fontsize=36:fontcolor=white:x=80:y=120:line_spacing=12"
    )
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-fflags",
        "+bitexact",
        "-flags",
        "+bitexact",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x1a1a2e:s={w}x{h}:d={seconds}:r={fps}",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=r=48000:cl=stereo:d={seconds}",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-x264-params",
        X264_PARAMS,
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-t",
        str(seconds),
        "-map_metadata",
        "-1",
        str(dest),
    ]
    subprocess.run(cmd, check=True, cwd=str(ROOT))
    return cmd


def concat_mp4s(ffmpeg: str, parts: list[Path], out: Path) -> list[str]:
    """拼接；禁用 xfade。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    lst = out.with_suffix(".concat.txt")
    lines = []
    for p in parts:
        ap = p.resolve().as_posix().replace("'", r"'\''")
        lines.append(f"file '{ap}'")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-fflags",
        "+bitexact",
        "-flags",
        "+bitexact",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(lst),
        "-c",
        "copy",
        "-map_metadata",
        "-1",
        str(out),
    ]
    subprocess.run(cmd, check=True, cwd=str(ROOT))
    return cmd


def write_rights_md(path: Path, rights: dict[str, Any], coverage: dict[str, Any]) -> None:
    sources = rights.get("sources")
    if isinstance(sources, list):
        sources_text = "；".join(str(x) for x in sources)
    else:
        sources_text = str(sources or "")
    lines = [
        "# 授权与 AI 使用说明",
        "",
        "## 素材来源",
        "",
        sources_text,
        "",
        "## 贡献者",
        "",
        "、".join(rights.get("contributors") or []) or "（无）",
        "",
        "## 已标注出镜（标注/桩，非自动辨认）",
        "",
        "、".join(rights.get("appeared_annotated") or []) or "（无标注）",
        "",
        "## 面孔 / 授权",
        "",
        str(rights.get("faces")),
        "",
        "## AI 协助",
        "",
    ]
    for a in rights.get("ai_assist") or []:
        lines.append(f"- {a}")
    lines += ["", "## 贡献者覆盖（派生）", ""]
    for row in coverage.get("coverage") or []:
        lines.append(
            f"- {row['person_id']}: contributed={row['contributed_seconds']}s "
            f"clips={','.join(row['contributed_clip_ids'])}"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def probe_media(ffprobe: str, path: Path) -> dict[str, Any]:
    data = json.loads(
        subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration,bit_rate,size",
                "-count_frames",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=nb_read_frames",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
    )
    fmt = data.get("format") or {}
    streams = data.get("streams") or [{}]
    frames = 0
    try:
        frames = int(float(streams[0].get("nb_read_frames") or 0))
    except (TypeError, ValueError):
        frames = 0
    return {
        "duration": float(fmt.get("duration") or 0),
        "bitrate_kbps": round(float(fmt.get("bit_rate") or 0) / 1000.0, 2),
        "bytes": int(fmt.get("size") or path.stat().st_size),
        "frames": frames,
    }


def probe_frames(ffprobe: str, path: Path) -> int:
    return probe_media(ffprobe, path)["frames"]


def decode_md5(ffmpeg: str, path: Path, stream: str) -> str:
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(path),
        "-map",
        f"0:{stream}",
        "-f",
        "md5",
        "-",
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return out.split("=")[-1].strip()


def render(
    project_id: str,
    *,
    rev: int = 1,
    mode: RenderMode = "full",
    timeline_path: Path | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """全量或局部渲染。partial：内容哈希命中则复用中间文件。"""
    ffmpeg, ffprobe = require_ffmpeg()
    proj = _project_dir(project_id)
    tl_path = timeline_path or proj / f"timeline_rev{rev}.json"
    if not tl_path.is_file():
        # 尝试 versions
        alt = proj / "versions" / f"rev{rev}.json"
        if alt.is_file():
            tl_path = alt
        else:
            raise FileNotFoundError(tl_path)
    timeline = json.loads(tl_path.read_text(encoding="utf-8"))
    validate_timeline(timeline)

    shots_doc = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    shots = {s["shot_id"]: s for s in shots_doc["shots"]}

    cast_ids = None
    cast_path = proj / "cast.json"
    if cast_path.is_file():
        cast_ids = [
            c["person_id"]
            for c in json.loads(cast_path.read_text(encoding="utf-8"))["cast"]
        ]
    else:
        fix = ROOT / "fixtures" / "cast.json"
        if fix.is_file():
            cast_ids = [
                c["person_id"] for c in json.loads(fix.read_text(encoding="utf-8"))["cast"]
            ]

    coverage = compute_coverage(timeline, shots_doc, cast_ids=cast_ids)
    timeline["coverage"] = coverage
    # 若指向 versions 文件，仍把派生写回 timeline_rev{n}
    out_tl = proj / f"timeline_rev{rev}.json"
    out_tl.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    target = timeline["target"]
    # 跨 rev 共享的内容寻址缓存（局部复用关键）
    cache_dir = proj / "render_cache" / "clips"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_dir = proj / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    final = Path(out_path) if out_path else out_dir / f"rev{rev}.mp4"

    # 源文件 sha 缓存
    source_hash: dict[str, str] = {}

    t0 = time.perf_counter()
    parts: list[Path] = []
    clip_logs: list[dict[str, Any]] = []
    rendered_n = 0
    reused_n = 0

    for clip in timeline["timeline"]["video"]:
        shot = shots[clip["shot_id"]]
        src = sources[shot["sid"]]
        work = ROOT / src["path"]
        if src["path"] not in source_hash:
            source_hash[src["path"]] = file_sha256(work)
        chash = clip_content_hash(
            source_sha256=source_hash[src["path"]],
            shot_id=clip["shot_id"],
            inn=float(clip["in"]),
            out=float(clip["out"]),
            target=target,
        )
        mid = cache_dir / f"{clip['clip_id']}_{chash}.mp4"
        c0 = time.perf_counter()
        cache_hit = False
        if mode == "partial" and mid.is_file() and mid.stat().st_size > 0:
            cache_hit = True
            reused_n += 1
        else:
            # full：强制重渲；partial：未命中则渲
            if mode == "full" and mid.is_file():
                mid.unlink()
            render_clip(
                ffmpeg,
                work=work,
                inn=float(clip["in"]),
                out=float(clip["out"]),
                dest=mid,
                target=target,
            )
            rendered_n += 1
        ms = int((time.perf_counter() - c0) * 1000)
        parts.append(mid)
        clip_logs.append(
            {
                "clip_id": clip["clip_id"],
                "shot_id": clip["shot_id"],
                "in": clip["in"],
                "out": clip["out"],
                "content_hash": chash,
                "path": str(mid.relative_to(ROOT)).replace("\\", "/"),
                "rendered": not cache_hit,
                "cache_hit": cache_hit,
                "ms": ms,
                "bytes": mid.stat().st_size,
                "expected_frames": int(
                    round((float(clip["out"]) - float(clip["in"])) * target["fps"])
                ),
            }
        )

    # 说明卡：按 rights 内容哈希，partial 可复用
    rights_blob = json.dumps(timeline["rights"], sort_keys=True, ensure_ascii=False)
    card_hash = hashlib.sha256(
        (rights_blob + RENDERER_VERSION + "endcard3").encode("utf-8")
    ).hexdigest()[:16]
    card = cache_dir / f"end_card_{card_hash}.mp4"
    c0 = time.perf_counter()
    card_hit = mode == "partial" and card.is_file() and card.stat().st_size > 0
    if not card_hit:
        if mode == "full" and card.is_file():
            card.unlink()
        render_end_card(
            ffmpeg, dest=card, rights=timeline["rights"], target=target, seconds=3.0
        )
        rendered_n += 1
    else:
        reused_n += 1
    card_ms = int((time.perf_counter() - c0) * 1000)
    parts.append(card)
    clip_logs.append(
        {
            "clip_id": "end_card",
            "content_hash": card_hash,
            "path": str(card.relative_to(ROOT)).replace("\\", "/"),
            "rendered": not card_hit,
            "cache_hit": card_hit,
            "ms": card_ms,
            "bytes": card.stat().st_size,
            "expected_frames": int(round(3.0 * target["fps"])),
        }
    )

    concat_mp4s(ffmpeg, parts, final)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    peak = _peak_rss_mb()

    rights_path = out_dir / f"rights_rev{rev}.md"
    write_rights_md(rights_path, timeline["rights"], coverage)

    meta = probe_media(ffprobe, final)
    log = {
        "rev": rev,
        "mode": mode,
        "renderer_version": RENDERER_VERSION,
        "environment": _env_info(ffmpeg),
        "clips": clip_logs,
        "totals": {
            "clips": len(timeline["timeline"]["video"]) + 1,
            "rendered": rendered_n,
            "reused": reused_n,
            "ms": elapsed_ms,
            "peak_rss_mb": peak,
        },
        "output": {
            "path": (
                str(final.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
                if final.resolve().is_relative_to(ROOT.resolve())
                else str(final).replace("\\", "/")
            ),
            "bytes": meta["bytes"],
            "bitrate_kbps": meta["bitrate_kbps"],
            "duration": meta["duration"],
            "frames": meta["frames"],
        },
        "note": "totals.ms / peak_rss_mb 仅记录，不是验收阈值",
        "coverage": coverage,
        "rights_md": str(rights_path.relative_to(ROOT)).replace("\\", "/"),
        # 兼容旧字段名
        "elapsed_ms": elapsed_ms,
    }
    log_name = f"render_log_rev{rev}_{mode}.json"
    (proj / log_name).write_text(
        json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # 同时写无 mode 后缀，便于查找最近一次
    (proj / f"render_log_rev{rev}.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return log


def render_full(
    project_id: str,
    *,
    rev: int = 1,
    timeline_path: Path | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    return render(
        project_id, rev=rev, mode="full", timeline_path=timeline_path, out_path=out_path
    )


def render_partial(
    project_id: str,
    *,
    rev: int = 1,
    timeline_path: Path | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    return render(
        project_id,
        rev=rev,
        mode="partial",
        timeline_path=timeline_path,
        out_path=out_path,
    )
