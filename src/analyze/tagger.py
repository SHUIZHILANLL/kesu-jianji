"""闭集打标：stub（规则桩）/ vlm（有 Key）。

口径：
- stub 的 who 来自 fixture 烧录文字对照表，who_source=stub；不是把 contributed_by 默认为出镜。
- vlm 的 who 仅内部参考，who_source=vlm；真实项目出镜仍以人工标注为准。
- 材料禁止写「系统能识别出镜」。
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Literal

from src.analyze.config import (
    EMOTION_SET,
    WHAT_SET,
    WHERE_SET,
)

TaggerMode = Literal["off", "stub", "vlm"]

# make_fixtures.py 烧录文案：drawtext 为「PersonX SID」。此处按 sid 对照烧录字，
# 故意不读 sources[].contributed_by，避免「贡献者=出镜者」静默耦合。
FIXTURE_BURNED_WHO: dict[str, list[str]] = {
    "S1a": ["PersonA"],
    "S1b": ["PersonA"],
    "S2a": ["PersonB"],
    "S2b": ["PersonB"],
    "S3": ["PersonC"],
    "S4": ["PersonD"],
    "S5": ["PersonE"],
    "S6": ["PersonF"],
}

FIXTURE_SCENE_TAGS: dict[str, dict[str, Any]] = {
    "S1a": {"where": ["户外"], "what": ["人群"], "emotion": ["轻松"], "usable": 0.86},
    "S1b": {"where": ["户外"], "what": ["发言"], "emotion": ["轻松"], "usable": 0.84},
    "S2a": {"where": ["礼堂"], "what": ["发言"], "emotion": ["热闹"], "usable": 0.80},
    "S2b": {"where": ["礼堂"], "what": ["空镜"], "emotion": ["安静"], "usable": 0.55},
    "S3": {"where": ["教室"], "what": ["发言"], "emotion": ["轻松"], "usable": 0.82},
    "S4": {"where": ["操场"], "what": ["运动"], "emotion": ["轻松"], "usable": 0.78},
    "S5": {"where": ["宿舍"], "what": ["讨论"], "emotion": ["轻松"], "usable": 0.80},
    # EXPECTED：可用性偏低，仍须被贡献者覆盖规则看见
    "S6": {"where": ["户外"], "what": ["空镜"], "emotion": ["安静"], "usable": 0.35},
}


def keyframe_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _clamp_closed(values: list[str], allowed: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for v in values:
        if v in allowed:
            out.append(v)
        elif v and "其他" not in out:
            out.append("其他")
    return out or ["其他"]


def _filter_who(who: list[str], cast_ids: set[str]) -> list[str]:
    return [p for p in who if p in cast_ids]


class TagCache:
    """按关键帧内容哈希缓存打标结果。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: dict[str, Any] = {}
        if path.is_file():
            self._data = json.loads(path.read_text(encoding="utf-8"))

    def get(self, key: str) -> dict[str, Any] | None:
        return self._data.get(key)

    def set(self, key: str, value: dict[str, Any]) -> None:
        self._data[key] = value

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def tag_stub(
    *,
    sid: str,
    keyframe: Path,
    asr_text: str,
    cast_ids: set[str],
) -> dict[str, Any]:
    """规则桩：烧录文字对照 + 场景表。who_source=stub。"""
    scene = FIXTURE_SCENE_TAGS.get(
        sid,
        {"where": ["其他"], "what": ["其他"], "emotion": ["其他"], "usable": 0.5},
    )
    burned = FIXTURE_BURNED_WHO.get(sid, [])
    who = _filter_who(list(burned), cast_ids)
    # 有 ASR 发言且 usable 不低时略抬 what
    what = list(scene["what"])
    if asr_text.strip() and "发言" not in what and scene["usable"] >= 0.4:
        what = ["发言"]
    return {
        "who": who,
        "who_source": "stub",
        "where": _clamp_closed(list(scene["where"]), WHERE_SET),
        "what": _clamp_closed(what, WHAT_SET),
        "emotion": _clamp_closed(list(scene["emotion"]), EMOTION_SET),
        "usable": float(scene["usable"]),
        "_meta": {
            "tagger": "stub",
            "note": "who 来自 fixture 烧录文字对照，非 contributed_by 默认拷贝，非自动辨认出镜",
            "keyframe": str(keyframe),
        },
    }


def _vlm_request(payload: dict[str, Any]) -> dict[str, Any]:
    """兼容 OpenAI 风格多模态 chat.completions。"""
    base = os.environ.get("VLM_BASE_URL", "").rstrip("/")
    key = os.environ.get("VLM_API_KEY", "")
    model = os.environ.get("VLM_MODEL", "qwen-vl-plus")
    if not base or not key:
        raise RuntimeError("缺少 VLM_BASE_URL / VLM_API_KEY")
    url = f"{base}/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": payload["messages"],
            "temperature": 0,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    # 期望模型返回 JSON 对象
    text = str(content).strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
    return json.loads(text)


def tag_vlm(
    *,
    sid: str,
    keyframe: Path,
    asr_text: str,
    cast_ids: set[str],
) -> dict[str, Any]:
    """VLM 闭集打标；失败重试 1 次，再失败标其他并降低 usable。"""
    import base64

    b64 = base64.b64encode(keyframe.read_bytes()).decode("ascii")
    cast_list = sorted(cast_ids)
    prompt = (
        "你是视频粗剪打标器。只输出 JSON，字段 who/where/what/emotion/usable。"
        f"who 只能从 {cast_list} 选择（可空数组）。"
        f"where 只能从 {list(WHERE_SET)}；what 只能从 {list(WHAT_SET)}；"
        f"emotion 只能从 {list(EMOTION_SET)}；usable 为 0~1 小数。"
        "不要解释。不要声称人脸识别。"
        f"ASR可选：「{asr_text[:80]}」。sid={sid}。"
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                },
            ],
        }
    ]
    last_err: Exception | None = None
    for _ in range(2):
        try:
            raw = _vlm_request({"messages": messages})
            who = _filter_who(list(raw.get("who") or []), cast_ids)
            return {
                "who": who,
                "who_source": "vlm",
                "where": _clamp_closed(list(raw.get("where") or []), WHERE_SET),
                "what": _clamp_closed(list(raw.get("what") or []), WHAT_SET),
                "emotion": _clamp_closed(list(raw.get("emotion") or []), EMOTION_SET),
                "usable": float(max(0.0, min(1.0, float(raw.get("usable", 0.5))))),
                "_meta": {
                    "tagger": "vlm",
                    "note": "VLM who 仅内部参考；出镜结论以人工标注为准",
                },
            }
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, ValueError) as e:
            last_err = e
    return {
        "who": [],
        "who_source": "vlm",
        "where": ["其他"],
        "what": ["其他"],
        "emotion": ["其他"],
        "usable": 0.3,
        "_meta": {
            "tagger": "vlm",
            "failed": True,
            "error": str(last_err),
            "note": "VLM 失败后降级为其他并降低 usable",
        },
    }


def apply_tagger(
    mode: TaggerMode,
    *,
    sid: str,
    keyframe: Path,
    asr_text: str,
    cast_ids: set[str],
    cache: TagCache | None = None,
) -> dict[str, Any]:
    if mode == "off":
        return {
            "who": [],
            "who_source": "stub",
            "where": [],
            "what": [],
            "emotion": [],
            "usable": 0.5,
        }

    cache_key = None
    if cache is not None and keyframe.is_file():
        cache_key = f"{mode}:{keyframe_sha256(keyframe)}"
        hit = cache.get(cache_key)
        if hit is not None:
            return dict(hit)

    if mode == "stub":
        tags = tag_stub(sid=sid, keyframe=keyframe, asr_text=asr_text, cast_ids=cast_ids)
    elif mode == "vlm":
        if not os.environ.get("VLM_API_KEY"):
            # 无 Key 自动落桩，保证 CI / 无网可跑
            tags = tag_stub(
                sid=sid, keyframe=keyframe, asr_text=asr_text, cast_ids=cast_ids
            )
            tags["_meta"] = {
                **tags.get("_meta", {}),
                "requested": "vlm",
                "fallback": "stub",
                "reason": "no VLM_API_KEY",
            }
        else:
            tags = tag_vlm(
                sid=sid, keyframe=keyframe, asr_text=asr_text, cast_ids=cast_ids
            )
    else:
        raise ValueError(mode)

    public = {k: v for k, v in tags.items() if not k.startswith("_")}
    if cache is not None and cache_key:
        cache.set(cache_key, public)
    return public
