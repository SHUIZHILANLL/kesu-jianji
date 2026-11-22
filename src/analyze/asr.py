"""整段音轨转写。优先 FunASR（paraformer-zh）；装不上 / 失败则 openai-whisper。

接口固定：transcribe_wav(path) -> {engine, text, segments:[{start,end,text}]}。
静音文件应返回空 text，不得抛错。
"""

from __future__ import annotations

import os
import wave
from pathlib import Path
from typing import Any

# 供报告写明实际引擎
_LAST_ENGINE: str | None = None


def last_engine() -> str | None:
    return _LAST_ENGINE


def _is_mostly_silent(wav_path: Path, *, peak_threshold: int = 400) -> bool:
    """粗测：最大绝对值采样低于阈值则视为静音。"""
    try:
        with wave.open(str(wav_path), "rb") as w:
            if w.getsampwidth() != 2:
                return False
            n = w.getnframes()
            if n == 0:
                return True
            # 读全部（fixture 很短）
            raw = w.readframes(n)
        import struct

        samples = struct.unpack("<" + "h" * (len(raw) // 2), raw)
        return max(abs(s) for s in samples) < peak_threshold
    except Exception:  # noqa: BLE001
        return False


def _empty_result(engine: str) -> dict[str, Any]:
    global _LAST_ENGINE
    _LAST_ENGINE = engine
    return {"engine": engine, "text": "", "segments": []}


def transcribe_funasr(wav_path: Path) -> dict[str, Any]:
    """FunASR：paraformer-zh + fsmn-vad + ct-punc（CPU）。"""
    from funasr import AutoModel

    device = os.environ.get("ASR_DEVICE", "cpu")
    model = AutoModel(
        model="paraformer-zh",
        vad_model="fsmn-vad",
        punc_model="ct-punc",
        device=device,
        disable_update=True,
    )
    res = model.generate(input=str(wav_path))
    # FunASR 返回格式因版本而异
    text = ""
    segments: list[dict[str, Any]] = []
    if isinstance(res, list) and res:
        item = res[0]
        text = (item.get("text") or "").strip()
        # timestamp: [[start_ms, end_ms], ...] 与文字对齐；或 sentence_info
        if "sentence_info" in item:
            for sent in item["sentence_info"]:
                segments.append(
                    {
                        "start": float(sent.get("start", 0)) / (
                            1000.0 if float(sent.get("start", 0)) > 50 else 1.0
                        ),
                        "end": float(sent.get("end", 0)) / (
                            1000.0 if float(sent.get("end", 0)) > 50 else 1.0
                        ),
                        "text": (sent.get("text") or "").strip(),
                    }
                )
        elif text:
            # 无句级时间戳时挂整段
            with wave.open(str(wav_path), "rb") as w:
                dur = w.getnframes() / float(w.getframerate() or 1)
            segments = [{"start": 0.0, "end": dur, "text": text}]
    global _LAST_ENGINE
    _LAST_ENGINE = "funasr"
    return {"engine": "funasr", "text": text, "segments": segments}


def transcribe_whisper(wav_path: Path) -> dict[str, Any]:
    """openai-whisper fallback（CPU，multilingual）。"""
    import whisper

    device = os.environ.get("ASR_DEVICE", "cpu")
    model_name = os.environ.get("WHISPER_MODEL", "base")
    model = whisper.load_model(model_name, device=device)
    result = model.transcribe(
        str(wav_path),
        language="zh",
        task="transcribe",
        fp16=False,
        verbose=False,
    )
    text = (result.get("text") or "").strip()
    segments = []
    for seg in result.get("segments") or []:
        t = (seg.get("text") or "").strip()
        if not t:
            continue
        segments.append(
            {
                "start": float(seg["start"]),
                "end": float(seg["end"]),
                "text": t,
            }
        )
    global _LAST_ENGINE
    _LAST_ENGINE = f"whisper:{model_name}"
    return {
        "engine": f"whisper:{model_name}",
        "text": text,
        "segments": segments,
    }


def transcribe_wav(wav_path: Path) -> dict[str, Any]:
    """整段转写。静音直接空结果；先 FunASR 再 whisper。"""
    wav_path = Path(wav_path)
    if not wav_path.is_file():
        raise FileNotFoundError(wav_path)
    if _is_mostly_silent(wav_path):
        return _empty_result("silent-skip")

    errors: list[str] = []
    try:
        return transcribe_funasr(wav_path)
    except Exception as e:  # noqa: BLE001
        errors.append(f"funasr: {e}")
    try:
        return transcribe_whisper(wav_path)
    except Exception as e:  # noqa: BLE001
        errors.append(f"whisper: {e}")
        raise RuntimeError(
            "ASR 全部失败（FunASR 与 whisper）。" + " | ".join(errors)
        ) from e
