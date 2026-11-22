"""ingest 管线：ffprobe → work / proxy / audio → ingest_manifest.json。"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from src.util.ffmpeg import require_ffmpeg

ROOT = Path(__file__).resolve().parents[2]

PERSON_RE = re.compile(r"Person[A-F]\b", re.IGNORECASE)

# 工作画幅：横版保留源分辨率；竖版 scale+pad 到 1920x1080 + setsar=1
WORK_TARGET_W = 1920
WORK_TARGET_H = 1080
PROXY_H = 540
WORK_FPS = 30


def _project_dir(project_id: str) -> Path:
    return ROOT / "data" / project_id


def probe_media(ffprobe: str, path: Path) -> dict[str, Any]:
    """记录原始媒体属性（命令行 ffprobe，非静态链接）。"""
    raw = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    data = json.loads(raw)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    width = int(v["width"]) if v and v.get("width") else 0
    height = int(v["height"]) if v and v.get("height") else 0
    # r_frame_rate 如 24/1
    fps = None
    if v and v.get("r_frame_rate"):
        num, _, den = v["r_frame_rate"].partition("/")
        if den and float(den) != 0:
            fps = float(num) / float(den)
    duration = float(fmt.get("duration") or 0.0)
    return {
        "path": str(path),
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "r_frame_rate": v.get("r_frame_rate") if v else None,
        "pix_fmt": v.get("pix_fmt") if v else None,
        "vcodec": v.get("codec_name") if v else None,
        "acodec": a.get("codec_name") if a else None,
        "sample_rate": int(a["sample_rate"]) if a and a.get("sample_rate") else None,
        "channels": int(a["channels"]) if a and a.get("channels") else None,
        "raw": data,
    }


def resolve_contributed_by(
    *,
    path: Path,
    explicit: str | None = None,
    sid_map: dict[str, str] | None = None,
    sid: str | None = None,
) -> str:
    """显式参数 → sources 清单 → 文件名 PersonX。无法识别则失败。"""
    if explicit:
        return explicit
    if sid and sid_map and sid in sid_map:
        return sid_map[sid]
    # 文件名 / 路径中的 PersonX
    m = PERSON_RE.search(path.name) or PERSON_RE.search(str(path))
    if m:
        # 规范化 PersonA 大小写
        token = m.group(0)
        return "Person" + token[-1].upper()
    raise ValueError(
        f"无法识别 contributed_by：{path}。"
        "请用 --contributor、fixtures/sources.json，或文件名含 PersonA…PersonF。"
    )


def _work_vf(width: int, height: int) -> str:
    """竖版 pad 到 1920x1080；横版保分辨率；一律 CFR 30 + yuv420p + setsar=1。"""
    if height > width:
        return (
            f"scale={WORK_TARGET_W}:{WORK_TARGET_H}:force_original_aspect_ratio=decrease,"
            f"pad={WORK_TARGET_W}:{WORK_TARGET_H}:(ow-iw)/2:(oh-ih)/2,"
            f"setsar=1,fps={WORK_FPS},format=yuv420p"
        )
    return f"setsar=1,fps={WORK_FPS},format=yuv420p"


def _proxy_vf() -> str:
    """540p 代理：按高度 540 scale+pad，setsar=1，与 work 同源 fps=30。"""
    # 16:9 → 960x540；竖版也会 pad 进 960x540 盒子
    w = int(PROXY_H * 16 / 9)  # 960
    return (
        f"scale={w}:{PROXY_H}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{PROXY_H}:(ow-iw)/2:(oh-ih)/2,"
        f"setsar=1,fps={WORK_FPS},format=yuv420p"
    )


def _run_ffmpeg(ffmpeg: str, args: list[str]) -> list[str]:
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
    subprocess.run(cmd, check=True)
    return cmd


def transcode_one(
    *,
    ffmpeg: str,
    ffprobe: str,
    src: Path,
    sid: str,
    project_id: str,
    contributed_by: str,
) -> dict[str, Any]:
    """单个源 → work / proxy / audio，返回 sources[] 条目 + 命令原文。"""
    proj = _project_dir(project_id)
    work_dir = proj / "work"
    proxy_dir = proj / "proxy"
    audio_dir = proj / "audio"
    for d in (work_dir, proxy_dir, audio_dir):
        d.mkdir(parents=True, exist_ok=True)

    original = probe_media(ffprobe, src)
    work_path = work_dir / f"{sid}.mp4"
    proxy_path = proxy_dir / f"{sid}_540p.mp4"
    audio_path = audio_dir / f"{sid}.wav"

    work_vf = _work_vf(original["width"], original["height"])
    proxy_vf = _proxy_vf()

    # work：CFR 30 / H.264 / yuv420p；竖版已含 scale+pad+setsar
    cmd_work = _run_ffmpeg(
        ffmpeg,
        [
            "-i",
            str(src),
            "-vf",
            work_vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(work_path),
        ],
    )

    # proxy：与 work 同源时间基（同 fps 滤镜），540p
    cmd_proxy = _run_ffmpeg(
        ffmpeg,
        [
            "-i",
            str(src),
            "-vf",
            proxy_vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(proxy_path),
        ],
    )

    # audio：16kHz / mono / pcm_s16le（供 ASR）
    cmd_audio = _run_ffmpeg(
        ffmpeg,
        [
            "-i",
            str(src),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(audio_path),
        ],
    )

    work_meta = probe_media(ffprobe, work_path)
    proxy_meta = probe_media(ffprobe, proxy_path)
    audio_meta = probe_media(ffprobe, audio_path)

    # 相对仓库根的路径，便于清单迁移
    def rel(p: Path) -> str:
        try:
            return p.relative_to(ROOT).as_posix()
        except ValueError:
            return str(p)

    entry = {
        "sid": sid,
        "path": rel(work_path),
        "proxy": rel(proxy_path),
        "audio": rel(audio_path),
        "duration": work_meta["duration"],
        "fps": WORK_FPS,
        "width": work_meta["width"],
        "height": work_meta["height"],
        "contributed_by": contributed_by,
        "original": {
            "path": rel(src) if src.is_relative_to(ROOT) else str(src),
            "duration": original["duration"],
            "width": original["width"],
            "height": original["height"],
            "fps": original["fps"],
            "r_frame_rate": original["r_frame_rate"],
            "pix_fmt": original["pix_fmt"],
        },
        "proxy_meta": {
            "width": proxy_meta["width"],
            "height": proxy_meta["height"],
            "fps": proxy_meta["fps"],
            "sample_aspect_ratio": "1:1",
        },
        "audio_meta": {
            "sample_rate": audio_meta["sample_rate"],
            "channels": audio_meta["channels"],
            "codec": audio_meta["acodec"],
        },
        "ffmpeg_commands": {
            "work": cmd_work,
            "proxy": cmd_proxy,
            "audio": cmd_audio,
        },
    }
    return entry


def load_sources_manifest(manifest_path: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """读取 fixtures/sources.json → (条目列表, sid→contributed_by)。"""
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = doc.get("sources") or []
    sid_map = {r["sid"]: r["contributed_by"] for r in rows if "sid" in r and "contributed_by" in r}
    return rows, sid_map


def run(
    project_id: str,
    input_paths: list[str | Path] | None = None,
    *,
    cast: list[dict[str, Any]] | None = None,
    inputs_from: str | Path | None = None,
    contributors: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """导入并归一化。返回 sources[]（含 path/proxy/audio/duration/fps/contributed_by）。

    contributed_by 解析顺序：contributors[sid] → inputs_from 清单 → 文件名 PersonX。
    不接 auto-editor（本期不做 time_map）。
    """
    ffmpeg, ffprobe = require_ffmpeg()
    proj = _project_dir(project_id)
    proj.mkdir(parents=True, exist_ok=True)

    sid_map: dict[str, str] = {}
    planned: list[tuple[str, Path, str | None]] = []  # sid, path, explicit contributor

    if inputs_from:
        mf = Path(inputs_from)
        if not mf.is_file():
            mf = ROOT / inputs_from
        rows, sid_map = load_sources_manifest(mf)
        for row in rows:
            sid = row["sid"]
            p = Path(row["path"])
            if not p.is_file():
                p = ROOT / row["path"]
            if not p.is_file():
                raise FileNotFoundError(f"清单源不存在: {row['path']}")
            planned.append((sid, p, row.get("contributed_by")))
    elif input_paths:
        for i, raw in enumerate(input_paths, start=1):
            p = Path(raw)
            if not p.is_file():
                p = ROOT / raw
            if not p.is_file():
                raise FileNotFoundError(f"输入不存在: {raw}")
            sid = p.stem
            planned.append((sid, p, (contributors or {}).get(sid)))
    else:
        raise ValueError("必须提供 input_paths 或 inputs_from")

    if contributors:
        sid_map = {**sid_map, **contributors}

    # cast 校验（若提供）：contributed_by 必须在 cast 内
    cast_ids = {c["person_id"] for c in cast} if cast else None

    sources: list[dict[str, Any]] = []
    for sid, path, explicit in planned:
        contributed_by = resolve_contributed_by(
            path=path, explicit=explicit, sid_map=sid_map, sid=sid
        )
        if cast_ids is not None and contributed_by not in cast_ids:
            raise ValueError(f"{sid}: contributed_by={contributed_by} 不在 cast 内")
        entry = transcode_one(
            ffmpeg=ffmpeg,
            ffprobe=ffprobe,
            src=path,
            sid=sid,
            project_id=project_id,
            contributed_by=contributed_by,
        )
        sources.append(entry)

    # 写入清单；附 cast（若有）
    cast_doc = None
    cast_path = ROOT / "fixtures" / "cast.json"
    if cast is not None:
        cast_doc = {
            "project_id": project_id,
            "scene": "graduation",
            "mode": "collaborative",
            "cast": cast,
        }
    elif cast_path.is_file():
        cast_doc = json.loads(cast_path.read_text(encoding="utf-8"))
        cast_doc["project_id"] = project_id

    if cast_doc is not None:
        (proj / "cast.json").write_text(
            json.dumps(cast_doc, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    manifest = {
        "version": 1,
        "project_id": project_id,
        "note": "P1 ingest：未使用 auto-editor；work/proxy/audio 同源时间基（CFR 30）。",
        "sources": sources,
    }
    (proj / "ingest_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    # 精简 sources.json 供后续阶段读取
    slim = [
        {
            "sid": s["sid"],
            "path": s["path"],
            "proxy": s["proxy"],
            "audio": s["audio"],
            "duration": s["duration"],
            "fps": s["fps"],
            "width": s["width"],
            "height": s["height"],
            "contributed_by": s["contributed_by"],
        }
        for s in sources
    ]
    (proj / "sources.json").write_text(
        json.dumps(
            {"version": 2, "project_id": project_id, "sources": slim},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return slim
