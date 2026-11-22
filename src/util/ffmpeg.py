"""全仓库统一解析 ffmpeg / ffprobe。

顺序：`tools/ffmpeg/`（含 bin/ 子目录）→ 系统 PATH。
有便携版时测试不得 skip。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

# 仓库根：src/util/ffmpeg.py → parents[2]
_ROOT = Path(__file__).resolve().parents[2]


def _candidate_paths(name: str) -> list[Path]:
    """name 为 'ffmpeg' 或 'ffprobe'。"""
    tools = _ROOT / "tools" / "ffmpeg"
    names = [name, f"{name}.exe"]
    out: list[Path] = []
    for n in names:
        out.append(tools / "bin" / n)
        out.append(tools / n)
    return out


def find_ffmpeg() -> str | None:
    """返回可执行路径；找不到返回 None。"""
    env = os.environ.get("FFMPEG_BIN", "").strip()
    if env and Path(env).is_file():
        return env
    for p in _candidate_paths("ffmpeg"):
        if p.is_file():
            return str(p)
    which = shutil.which("ffmpeg")
    return which


def find_ffprobe() -> str | None:
    """返回可执行路径；找不到返回 None。"""
    env = os.environ.get("FFPROBE_BIN", "").strip()
    if env and Path(env).is_file():
        return env
    for p in _candidate_paths("ffprobe"):
        if p.is_file():
            return str(p)
    which = shutil.which("ffprobe")
    return which


def require_ffmpeg() -> tuple[str, str]:
    """返回 (ffmpeg, ffprobe)；缺任一则抛 FileNotFoundError。"""
    ff = find_ffmpeg()
    fp = find_ffprobe()
    missing = []
    if not ff:
        missing.append("ffmpeg")
    if not fp:
        missing.append("ffprobe")
    if missing:
        raise FileNotFoundError(
            "未找到 "
            + "/".join(missing)
            + "。请放置 tools/ffmpeg/ 便携版或加入系统 PATH。"
        )
    return ff, fp  # type: ignore[return-value]
