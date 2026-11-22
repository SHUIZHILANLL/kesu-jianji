"""Agent 工具白名单（P7）。

允许：list_shots / get_shot / get_coverage / propose_timeline / draft_narration
禁止：删文件、任意 Shell、「识别出镜」。
"""

from __future__ import annotations

from typing import Any, Callable

from src.plan.coverage import compute_coverage
from src.plan.rules import _pick_window, _usable, rules_storyboard

TOOL_NAMES = (
    "list_shots",
    "get_shot",
    "get_coverage",
    "propose_timeline",
    "draft_narration",
)

SYSTEM_PROMPT = """你是「可溯剪辑」的排片助手。场景：多人毕业纪念 / 招新回顾。
硬约束：
1. 有可用镜头时，每位贡献者至少采用一段（contributed_by）。
2. 每 clip 必须有可追溯的 why（role / based_on / confidence）。
3. 不得发明 shot_id，不得使用 cast 之外的人。
4. 只能调用工具：list_shots、get_shot、get_coverage、propose_timeline、draft_narration。
5. 不许删文件、不许执行任意命令、不许「识别出镜」。
6. 出镜仅来自已有 tags.who 标注；贡献者覆盖由系统按 contributed_by 计算。
"""


class ToolContext:
    def __init__(
        self,
        *,
        shots_doc: dict[str, Any],
        cast: list[dict[str, Any]],
        theme: str,
        project_id: str,
        anchors: list[str] | None = None,
        inject_invalid: int = 0,
    ) -> None:
        self.shots_doc = shots_doc
        self.cast = cast
        self.theme = theme
        self.project_id = project_id
        self.anchors = list(anchors or [])
        self.inject_invalid = int(inject_invalid)
        self._shot_index = {s["shot_id"]: s for s in shots_doc["shots"]}
        self._sources = {s["sid"]: s for s in shots_doc["sources"]}
        self.last_proposal: dict[str, Any] | None = None
        self.call_log: list[dict[str, Any]] = []

    def dispatch(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        if name not in TOOL_NAMES:
            raise ValueError(f"工具不在白名单: {name}")
        arguments = arguments or {}
        fn: Callable[..., Any] = getattr(self, name)
        result = fn(**arguments)
        self.call_log.append({"tool": name, "arguments": arguments, "ok": True})
        return result

    def list_shots(self) -> list[dict[str, Any]]:
        out = []
        for sh in self.shots_doc["shots"]:
            src = self._sources.get(sh["sid"], {})
            out.append(
                {
                    "shot_id": sh["shot_id"],
                    "sid": sh["sid"],
                    "start": sh["start"],
                    "end": sh["end"],
                    "contributed_by": src.get("contributed_by"),
                    "usable": _usable(sh),
                    "where": (sh.get("tags") or {}).get("where") or [],
                    "who": (sh.get("tags") or {}).get("who") or [],
                    "who_source": (sh.get("tags") or {}).get("who_source"),
                }
            )
        return out

    def get_shot(self, shot_id: str) -> dict[str, Any]:
        if shot_id not in self._shot_index:
            raise KeyError(f"未知 shot_id: {shot_id}")
        sh = self._shot_index[shot_id]
        src = self._sources[sh["sid"]]
        return {
            "shot": sh,
            "contributed_by": src["contributed_by"],
            "source_path": src.get("path"),
        }

    def get_coverage(self, timeline: dict[str, Any] | None = None) -> dict[str, Any]:
        cast_ids = [c["person_id"] for c in self.cast]
        if timeline is None:
            # 空时间线 → 全 0
            empty = {
                "version": 2,
                "rev": 1,
                "project_id": self.project_id,
                "target": {
                    "w": 1920,
                    "h": 1080,
                    "fps": 30,
                    "sar": "1:1",
                    "audio": {"codec": "aac", "rate": 48000, "ch": 2},
                },
                "timeline": {"video": [], "narration": []},
                "rights": {"sources": [], "faces": "", "ai_assist": []},
            }
            return compute_coverage(empty, self.shots_doc, cast_ids=cast_ids)
        return compute_coverage(timeline, self.shots_doc, cast_ids=cast_ids)

    def draft_narration(self, clip_id: str, role: str = "", person_id: str = "") -> str:
        if role == "opening":
            return "毕业纪念的开场"
        if role == "closing":
            return "纪念的收尾"
        if person_id:
            return f"这是 {person_id} 贡献的片段"
        return f"片段 {clip_id}"

    def propose_timeline(self, anchors: list[str] | None = None) -> dict[str, Any]:
        """提出时间线。可注入非法结果以测 fallback（仅测试）。"""
        use_anchors = list(anchors if anchors is not None else self.anchors)
        if self.inject_invalid > 0:
            self.inject_invalid -= 1
            bad = {
                "version": 2,
                "rev": 1,
                "project_id": self.project_id,
                # 故意缺 target / timeline / rights → Schema 失败
                "engine": "agent",
                "broken": True,
            }
            self.last_proposal = bad
            return bad

        if use_anchors:
            doc = _anchors_storyboard(
                self.shots_doc,
                anchors=use_anchors,
                theme=self.theme,
                cast=self.cast,
                project_id=self.project_id,
                draft_narration=self.draft_narration,
            )
        else:
            doc = rules_storyboard(
                self.shots_doc,
                theme=self.theme,
                cast=self.cast,
                project_id=self.project_id,
                rev=1,
            )
            doc["engine"] = "agent"
            ai = list(doc.get("rights", {}).get("ai_assist") or [])
            if "Agent 排片（离线桩/工具）" not in ai:
                ai.append("Agent 排片（离线桩/工具）")
            doc.setdefault("rights", {})["ai_assist"] = ai

        self.last_proposal = doc
        return doc


def _anchors_storyboard(
    shots_doc: dict[str, Any],
    *,
    anchors: list[str],
    theme: str,
    cast: list[dict[str, Any]],
    project_id: str,
    draft_narration: Callable[..., str],
) -> dict[str, Any]:
    """半自动：用户锚点固定顺序；中间补镜；贡献者覆盖仍生效。"""
    if not (3 <= len(anchors) <= 5):
        # 仍允许，但写入 warnings；任务书写 3–5
        pass
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    shots = {s["shot_id"]: s for s in shots_doc["shots"]}
    cast_ids = [c["person_id"] for c in cast]
    warnings: list[str] = []

    for aid in anchors:
        if aid not in shots:
            raise KeyError(f"锚点未知 shot_id: {aid}")

    selected: list[dict[str, Any]] = []
    used: set[str] = set()

    def add_shot(shot_id: str, role: str, why_role: str, based: list[str]) -> None:
        sh = shots[shot_id]
        inn, out = _pick_window(sh, 5.0)
        selected.append(
            {
                "shot": sh,
                "in": inn,
                "out": out,
                "role": role,
                "why": {
                    "role": why_role,
                    "based_on": based,
                    "confidence": min(0.95, 0.55 + 0.4 * _usable(sh)),
                },
            }
        )
        used.add(shot_id)

    # 1) 按锚点顺序铺主轴
    for i, aid in enumerate(anchors):
        role = "opening" if i == 0 else ("closing" if i == len(anchors) - 1 else "activity")
        add_shot(
            aid,
            role,
            f"用户锚点 {aid}",
            ["user:anchor", "source:contributed_by", f"theme:{theme}"],
        )

    # 2) 贡献者覆盖：尚未出现的人，在锚点之间插入一段
    covered = {
        sources[item["shot"]["sid"]]["contributed_by"] for item in selected
    }
    by_person: dict[str, list[dict[str, Any]]] = {pid: [] for pid in cast_ids}
    for sh in shots_doc["shots"]:
        pid = sources[sh["sid"]]["contributed_by"]
        by_person.setdefault(pid, []).append(sh)

    inserts: list[dict[str, Any]] = []
    for pid in cast_ids:
        if pid in covered:
            continue
        cands = [s for s in by_person.get(pid) or [] if s["shot_id"] not in used]
        if not cands:
            warnings.append(f"{pid} 没有任何贡献镜头，无法满足贡献者覆盖。")
            continue
        best = max(cands, key=_usable)
        inn, out = _pick_window(best, 5.0)
        inserts.append(
            {
                "shot": best,
                "in": inn,
                "out": out,
                "role": "contributor_coverage",
                "why": {
                    "role": f"保证采用 {pid} 贡献的镜头",
                    "based_on": [
                        "source:contributed_by",
                        "fairness:min_contributor_coverage",
                        "user:anchor_fill",
                    ],
                    "confidence": min(0.95, 0.55 + 0.4 * _usable(best)),
                },
            }
        )
        used.add(best["shot_id"])
        covered.add(pid)

    # 将覆盖补镜插到中间（首锚点之后）
    if inserts:
        head, tail = selected[:1], selected[1:]
        selected = head + inserts + tail

    video_clips = []
    narrations = []
    for i, item in enumerate(selected, start=1):
        clip_id = f"c{i}"
        sh = item["shot"]
        pid = sources[sh["sid"]]["contributed_by"]
        video_clips.append(
            {
                "clip_id": clip_id,
                "shot_id": sh["shot_id"],
                "in": item["in"],
                "out": item["out"],
                "transition": {"type": "none"},
                "why": item["why"],
            }
        )
        text = draft_narration(
            clip_id, role=item["role"], person_id=pid
        )
        narrations.append(
            {
                "narration_id": f"n{i}",
                "at": clip_id,
                "text": text,
                "tts": None,
                "duck_db": -12,
            }
        )

    if len(anchors) < 3 or len(anchors) > 5:
        warnings.append(f"建议锚点 3–5 个，当前 {len(anchors)} 个。")

    rights = {
        "sources": ["fixture 或自采，按源标注贡献者"],
        "faces": "演示素材需授权；fixture 无真实人脸",
        "ai_assist": ["Agent 半自动锚点排片", "旁白草稿", "贡献者覆盖约束"],
        "contributors": sorted(
            {
                sources[x["shot"]["sid"]]["contributed_by"]
                for x in selected
            }
        ),
        "appeared_annotated": sorted(
            {
                p
                for x in selected
                for p in ((x["shot"].get("tags") or {}).get("who") or [])
            }
        ),
        "narration_ai": [n["narration_id"] for n in narrations],
    }

    doc: dict[str, Any] = {
        "version": 2,
        "rev": 1,
        "project_id": project_id,
        "target": {
            "w": 1920,
            "h": 1080,
            "fps": 30,
            "sar": "1:1",
            "audio": {"codec": "aac", "rate": 48000, "ch": 2},
        },
        "timeline": {"video": video_clips, "narration": narrations},
        "rights": rights,
        "warnings": warnings,
        "engine": "agent",
        "theme": theme,
        "anchors": anchors,
    }
    doc["coverage"] = compute_coverage(doc, shots_doc, cast_ids=cast_ids)
    return doc
