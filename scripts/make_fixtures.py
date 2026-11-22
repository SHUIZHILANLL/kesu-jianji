#!/usr/bin/env python3
"""生成 8 段可复现夹具（中文语音，无真实人脸）。正式入口；幂等。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.util.ffmpeg import require_ffmpeg  # noqa: E402

OUT = ROOT / "fixtures"
TTS_DIR = OUT / "_tts"
FONT = ROOT / "tools" / "fonts" / "arial.ttf"

# 总时长约 56s（落在 50–60）
# audio: speech | silent | none(无音轨用静音 aac)
# speech_at: (start, 使用的 wav stem)；silence_gap: 在 speech 轨上插入静音窗


@dataclass(frozen=True)
class ClipSpec:
    sid: str
    person: str
    duration: float
    color: str
    width: int
    height: int
    fps: int
    audio: str  # "speech" | "silent"
    phrase_key: str | None  # TTS 文件名 stem
    speech_start: float  # 语音放入时间线的起点
    silence_start: float | None = None
    silence_dur: float | None = None
    where_label: str = "户外"
    notes: str = ""


CLIPS: list[ClipSpec] = [
    ClipSpec("S1a", "PersonA", 8.0, "0xC0392B", 1280, 720, 30, "speech", "biye", 1.0, None, None, "户外", "中文语音 1.0–≈4.0"),
    ClipSpec("S1b", "PersonA", 6.0, "0xE74C3C", 1280, 720, 30, "speech", "zuihou", 1.0, None, None, "户外", "中文语音 1.0–≈3.0"),
    ClipSpec("S2a", "PersonB", 8.0, "0x8E44AD", 1280, 720, 30, "speech", "biye", 0.5, 3.5, 2.5, "礼堂", "中文语音且含 ≥2s 静音"),
    ClipSpec("S2b", "PersonB", 6.0, "0x9B59B6", 1280, 720, 30, "silent", None, 0.0, None, None, "礼堂", "无语音，测 asr 为空"),
    ClipSpec("S3", "PersonC", 6.0, "0x2980B9", 1280, 720, 30, "speech", "jiaoshi", 1.0, None, None, "教室", "中文语音"),
    ClipSpec("S4", "PersonD", 6.0, "0x27AE60", 1280, 720, 24, "speech", "zuihou", 1.0, None, None, "操场", "24fps，验归一化"),
    ClipSpec("S5", "PersonE", 8.0, "0xF39C12", 1080, 1920, 30, "speech", "biye", 1.0, None, None, "宿舍", "竖版，验 scale+pad"),
    ClipSpec("S6", "PersonF", 8.0, "0x7F8C8D", 1280, 720, 30, "silent", None, 0.0, None, None, "户外", "静音全程，可用性偏低"),
]

PHRASES = {
    "biye": "我们毕业了",
    "zuihou": "这是最后一天",
    "jiaoshi": "今天在教室集合",
}


def ensure_font() -> Path:
    FONT.parent.mkdir(parents=True, exist_ok=True)
    if FONT.is_file():
        return FONT
    for cand in (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/c/Windows/Fonts/arial.ttf"),
    ):
        if cand.is_file():
            FONT.write_bytes(cand.read_bytes())
            return FONT
    raise FileNotFoundError("缺少 tools/fonts/arial.ttf，且系统无 arial 可拷贝")


def _synthesize_windows_sapi(key: str, text: str) -> Path:
    """Windows 本机中文语音（如 Microsoft Huihui），无外网。"""
    wav = TTS_DIR / f"{key}.wav"
    # 通过 PowerShell System.Speech，避免依赖 edge-tts 网络
    ps = f"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = $s.GetInstalledVoices() | ForEach-Object {{ $_.VoiceInfo }}
$zh = $voices | Where-Object {{ $_.Culture.Name -like 'zh*' }} | Select-Object -First 1
if (-not $zh) {{ throw 'No Chinese SAPI voice installed' }}
$s.SelectVoice($zh.Name)
$s.Rate = -1
$s.SetOutputToWaveFile('{wav.as_posix()}')
$s.Speak('{text}')
$s.Dispose()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        check=True,
    )
    if not wav.is_file():
        raise FileNotFoundError(wav)
    return wav


def _synthesize_edge_tts(key: str, text: str) -> Path:
    import asyncio

    import edge_tts

    mp3 = TTS_DIR / f"{key}.mp3"
    wav = TTS_DIR / f"{key}.wav"

    async def _run() -> None:
        communicate = edge_tts.Communicate(text, voice="zh-CN-XiaoxiaoNeural")
        await communicate.save(str(mp3))

    asyncio.run(_run())
    ff, _ = require_ffmpeg()
    subprocess.run(
        [
            ff,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(mp3),
            "-ar",
            "48000",
            "-ac",
            "2",
            str(wav),
        ],
        check=True,
    )
    mp3.unlink(missing_ok=True)
    return wav


def ensure_tts_wavs() -> None:
    """优先复用 fixtures/_tts；缺失则 edge-tts，再失败则 Windows 中文 SAPI。"""
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    missing = [k for k in PHRASES if not (TTS_DIR / f"{k}.wav").is_file()]
    if not missing:
        return
    for k in missing:
        text = PHRASES[k]
        try:
            _synthesize_edge_tts(k, text)
            print(f"TTS edge-tts -> {k}.wav")
            continue
        except Exception as e:  # noqa: BLE001 — 有本机 SAPI 兜底
            print(f"edge-tts failed for {k}: {e}")
        try:
            _synthesize_windows_sapi(k, text)
            print(f"TTS Windows SAPI -> {k}.wav")
        except Exception as e:  # noqa: BLE001
            raise SystemExit(
                "无法生成中文语音。"
                "请预置 fixtures/_tts/*.wav，或安装 edge-tts / 中文 SAPI 语音包。"
                f" key={k} err={e}"
            ) from e

def probe_duration(ffprobe: str, path: Path) -> float:
    out = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_clip(ffmpeg: str, font: Path, spec: ClipSpec) -> Path:
    out = OUT / f"{spec.sid}.mp4"
    size = f"{spec.width}x{spec.height}"
    # 相对路径避免 Windows 盘符冒号干扰 drawtext
    font_rel = "tools/fonts/arial.ttf"
    label = f"{spec.person} {spec.sid}"
    vf = (
        f"drawtext=fontfile={font_rel}:text='{label}':fontsize=56:fontcolor=white:"
        f"x=(w-text_w)/2:y=(h-text_h)/2:box=1:boxcolor=black@0.45"
    )

    cmd: list[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={spec.color}:s={size}:d={spec.duration}:r={spec.fps}",
    ]

    if spec.audio == "speech":
        assert spec.phrase_key
        wav = TTS_DIR / f"{spec.phrase_key}.wav"
        if not wav.is_file():
            raise FileNotFoundError(wav)
        cmd += ["-i", str(wav)]
        # adelay 把语音放到 speech_start；再 pad 到视频时长；可选静音窗
        delay_ms = int(round(spec.speech_start * 1000))
        afilters = [f"adelay={delay_ms}|{delay_ms}", f"apad=whole_dur={spec.duration}"]
        if spec.silence_start is not None and spec.silence_dur is not None:
            sil_end = spec.silence_start + spec.silence_dur
            afilters.append(
                f"volume=enable='between(t\\,{spec.silence_start}\\,{sil_end})':volume=0"
            )
        afilter = ",".join(afilters)
        cmd += [
            "-filter_complex",
            f"[0:v]{vf}[v];[1:a]{afilter}[a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
        ]
    else:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-vf",
            vf,
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-shortest",
        ]

    cmd += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(spec.fps),
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-t",
        str(spec.duration),
        str(out),
    ]
    subprocess.run(cmd, check=True, cwd=str(ROOT))
    return out


def write_cast() -> None:
    doc = {
        "project_id": "p_fixture_001",
        "scene": "graduation",
        "mode": "collaborative",
        "cast": [
            {"person_id": f"Person{c}", "display": f"Person{c}", "role": "contributor"}
            for c in "ABCDEF"
        ],
    }
    (OUT / "cast.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def write_sources() -> None:
    sources = []
    for spec in CLIPS:
        sources.append(
            {
                "sid": spec.sid,
                "path": f"fixtures/{spec.sid}.mp4",
                "contributed_by": spec.person,
                "design_duration": spec.duration,
                "design_fps": spec.fps,
                "design_size": f"{spec.width}x{spec.height}",
                "audio": spec.audio,
                "notes": spec.notes,
            }
        )
    doc = {
        "project_id": "p_fixture_001",
        "scene": "graduation",
        "mode": "collaborative",
        "sources": sources,
    }
    (OUT / "sources.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def write_expected(ffprobe: str) -> None:
    rows = []
    for spec in CLIPS:
        path = OUT / f"{spec.sid}.mp4"
        dur = probe_duration(ffprobe, path)
        if spec.audio == "silent":
            audio_desc = "无语音 / 静音全程"
        elif spec.silence_start is not None:
            audio_desc = f"中文语音，且含 ≥{spec.silence_dur:g}s 静音@{spec.silence_start:g}"
        else:
            audio_desc = f"中文语音（约 {spec.speech_start:.1f}s 起）"
        content = f"{spec.where_label}色块，文字常驻"
        if spec.notes:
            content = f"{content}；{spec.notes}"
        rows.append(
            f"| {spec.sid}.mp4 | {dur:.1f} | {spec.fps} | {spec.width}x{spec.height} | "
            f"{audio_desc} | {spec.person} | {content} |"
        )
    body = f"""# fixtures 预期清单（P2/P3 验收引用此文件）

生成时间（UTC）：{datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
文字用 drawtext **全程常驻**，不产生出现/闪烁/动画，故**不产生额外切点**。
无真实人脸。贡献者覆盖由 `contributed_by` 计算；出镜仅 fixture 桩或人工标注，**不是**系统识别。

## 文件与贡献者

| 文件 | 时长 | fps | 分辨率 | 音频 | 贡献者 | 内容 |
|---|---|---|---|---|---|---|
{chr(10).join(rows)}

## 预期切点（秒，容差 ±0.4）

- 每段内部无额外切点（文字常驻，不产生内容跳变）
- 段与段之间由独立文件分隔，不拼接成单文件

## 故意缺失 / 边界

- S2b、S6 无语音 → asr.text 应为空，且不得报错
- 未提供「图书馆」场景 → 体检可列为缺失场景（P3）
- S5 竖版 → ingest 后画面应为 1920x1080 且 setsar=1
- S4 为 24fps → ingest 后 30fps
- PersonA / PersonB 各有两段，供 P5 测「删一段还剩一段」
- S2a 含 ≥2s 静音窗；至少 4 段有中文语音（非正弦波）

## 容差

- 时长相对设计值 ±0.1s
- 切点对照（P2）相对预期 ±0.4s
"""
    (OUT / "EXPECTED.md").write_text(body, encoding="utf-8")


def write_manifest(ffprobe: str) -> None:
    lines = [
        "# fixtures manifest — generated by scripts/make_fixtures.py",
        f"# date: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
    ]
    for spec in CLIPS:
        path = OUT / f"{spec.sid}.mp4"
        dur = probe_duration(ffprobe, path)
        meta = subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,r_frame_rate",
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
        ).strip()
        lines.append(
            f"{spec.sid}.mp4\tduration={dur}\tstream={meta}\tsha256={sha256_file(path)}"
        )
    (OUT / "MANIFEST.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def cleanup_legacy() -> None:
    """去掉 P0 的 S1–S6 旧文件名，避免测试扫到多余 mp4。"""
    for i in range(1, 7):
        p = OUT / f"S{i}.mp4"
        if p.is_file():
            p.unlink()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = require_ffmpeg()
    print(f"Using FFMPEG={ffmpeg}")
    print(f"Using FFPROBE={ffprobe}")
    font = ensure_font()
    print(f"Using FONT={font}")
    ensure_tts_wavs()
    cleanup_legacy()
    for spec in CLIPS:
        path = make_clip(ffmpeg, font, spec)
        print(f"wrote {path.name}")
    write_cast()
    write_sources()
    write_expected(ffprobe)
    write_manifest(ffprobe)
    print((OUT / "MANIFEST.txt").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
