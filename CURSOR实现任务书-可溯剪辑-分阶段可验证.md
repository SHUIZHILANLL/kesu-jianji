# 分阶段实现任务书（交给 Cursor 执行）· 可溯剪辑

> 给编码助手的执行说明，不是给评委看的计划书。
> 作品名：**可溯剪辑**（全仓库、注释、界面文案统一用这个，禁止使用「逐帧可控」）。
> 定位：面向多人素材的协作粗剪。AI 剪完，要能查凭什么这么剪，能改，改前能预告，改完能回退。
> 赛题：第二十届全国大学生软件创新大赛 · 赛题 3「AI＋影像」
> 日期：2026-11-17（v2.1，在已通过的 P0 之上做增量补丁，不推倒重来）
> 用法：将本文件放在仓库根目录。每次只做**一个**未完成阶段。阶段结束必须跑验收，把命令、输出和结论写入 `docs/phase-reports/PXX.md`，通过后才能进入下一阶段。

### 本版相对 v2 的变更（复查用）

- P0 保持「已通过」，不重做骨架。新增 **P0.1**：夹具改中文语音、补 `EXPECTED.md`、Schema / CLI 修订，通过后才能开 P1。
- 口径修正：系统保证的是**贡献者覆盖**（`contributed_by` 可算）；**出镜**以人工标注（fixture 可用桩）为准。材料禁止写「系统能识别出镜」。
- `narration` 改用 `narration_id`；补丁用 `target_id` + `target_kind`。
- 命令行统一为 `--tagger`、`--rev`（见 §1 表）。`--skip-vlm` 作废。
- `coverage` 按需计算，含 `contributed_seconds` 与 `appeared_seconds`，不作为可手写的权威字段持久化。
- 其余工程补丁：代理上切镜、先转写再对长镜补切、解码后哈希、`forbid_drop`、更完整的 `render_log`、项目删除与隐私说明、仓库级 git 匿名、工期与计划书并行轨道。
- 明确不接受：禁止已有的 `.sh`、把「初赛 60 分不看代码」写进执行策略、有便携 FFmpeg 时仍因系统 PATH 缺失而跳过测试。

---

## 0. 执行规则（每次开工先读完本节）

1. **一次只做当前阶段**。不要提前实现后一阶段功能，除非当前验收明确需要一个最小桩，且须在报告里标明是桩。
2. **先验收，后声称完成**。每个阶段都有验收命令和通过标准。完整命令和关键输出必须粘进阶段报告。缺报告 = 未完成。
3. **不通过就停在本阶段**，修到通过为止，不要带着红灯往下做。
4. **改接口或 Schema 必须升版本**，并在报告里写原因；不要悄悄改字段名。
5. 关键路径（时间线 Schema、覆盖统计、补丁与预告、渲染命令）必须有清楚注释，方便队员复查。
6. 提交信息、注释、仓库名、素材文件名中，**不得出现真实校名、队员姓名、学号、实验室名**。人物一律用 `PersonA` … `PersonF` 这类代号。仓库级设置：`git config --local user.name "TeamA-Dev"`，使用匿名邮箱（例如 `teama-dev@users.noreply.example`）。仓库保持私有；如需公开须先清理提交历史。

### 0.1 硬约束（违反即做错）

- 不自训模型，不微调，不改开源模型权重。不做人脸识别或人脸识别训练。
- **身份口径（对外必须一致）**：
  - **贡献者覆盖**由系统根据 `contributed_by` 计算：谁的素材被采用、采用了多久。这是公平约束的硬指标。
  - **出镜**只基于人工标注，或 fixture 上的规则桩 / 闭集打标（`who_source=manual|stub|filename|vlm`）。真实素材在 P10 由队员手标，`who_source=manual`。
  - 材料、README、界面、答辩口径统一为：「贡献者覆盖由系统计算；出镜者由人工标注（演示项目为 6 人手动确认）。」**禁止**出现「系统能识别出镜」「系统识别人脸」等表述。
- 不把大模型放到端侧 / Android。推理只在服务端或本机开发环境。
- 不做文生视频、AI 生成画面、自动音乐卡点、一键模板成片。
- 不做在线多人同时编辑、评论流、账号系统。协作通过「版本 + 覆盖 / 出镜 diff + 回滚」体现，不通过实时共编。
- 不整仓 fork、不复制 OpenChatCut、StoryToolkitAI、FunClip、autocut、MoneyPrinterTurbo、ShortGPT 的代码作为作品主体。允许阅读思路，实现必须自写。
- 不要引入 AGPL 依赖。优先 MIT / Apache-2.0 / BSD。第三方写入 `THIRD_PARTY_NOTICES.md`。
- `auto-editor` **只允许出现在 ingest 预处理**，禁止进入最终渲染链。
- 全程使用**源视频时间基**。禁止「先把视频剪碎再转写」。时间线里的 `in` / `out` 是相对源视频的秒数。
- 不要把「12 秒出片」或任何未实测的耗时写成断言、界面文案或测试阈值。局部重渲要计时并记录，数字等实测后再写。
- 不要实现「否决某镜后自动改变下次粗剪偏好」——不在本期范围，材料里也不许预先写上。改稿只影响**当前这一版**时间线。
- 界面和文档禁止出现「逐帧」「一键成片」「赋能」「一站式」「全链路」这类词。产品词统一为：可溯、可预告、可回退。

### 0.2 场景与最小产品

锁定场景（不要两个并列开发）：**班级毕业纪念**（优先）或 **社团招新回顾**。二选一写进配置 `theme.scene`，默认 `graduation`。

场景事实（验收和演示都按这个造数据）：

- 一次活动，约 6 人各自拍摄，合计约 20–40 段素材（初赛单次处理仍限制 ≤5 分钟、≤60 个镜头）。
- 痛点不是「不会剪」，而是：谁都不想被剪掉；改一处要顾及其他人；改坏了回不去；导出还要说清谁贡献了素材、已标注的谁出镜、能否分享。
- 允许第二条入口 **个人模式**（`theme.mode=personal`）：走同一条时间线（粗剪、why、预告、回滚、导出），关闭贡献者覆盖约束和「谁被完全去掉」的警告。初赛演示和计划书仍只讲多人场景，不要为此另做一套界面。

必须跑通的闭环：

```
多人素材上传（带来源贡献者）
  → 转码 / 代理 / 抽音
  → 切镜头 + 转写 + 闭集打标 → shots.json
  → 体检报告（含每位贡献者是否被覆盖、缺谁、谁过少；已标注时同时列出镜）
  → 规则或 Agent 排出带 why 的时间线（有可用镜头时，每位贡献者至少采用一段）
  → 改一处：先预告「动哪些片段、时长怎么变、谁的贡献 / 出镜怎么变」
  → 确认后只重渲 dirty 片段，再拼接
  → 可回滚到任意 rev
  → 导出成片 + 授权 / AI 使用说明（谁贡献、已标注的谁出镜、哪段是 AI 旁白）
```

本期明确不做：自然语言检索镜头、双版本 / 多视角自动成片、实时拍摄指导、配乐卡点、偏好学习、实时共编。

### 0.3 一句话（代码注释和 README 首段用这个，不要改写花哨版）

本系统把 AI 粗剪当成可溯、可预告、可回退的草稿，而不是一次性成片。面向多人素材：改动必须能看出动了谁，不同意可以回滚。

---

## 1. 仓库约定

```
repo/
  README.md
  THIRD_PARTY_NOTICES.md
  pyproject.toml
  .env.example
  CURSOR实现任务书-可溯剪辑-分阶段可验证.md
  fixtures/                 # 可复现素材，无真实人脸
    EXPECTED.md
    sources.json            # 由 make_fixtures 生成：路径与 contributed_by
    _tts/                   # 可选：预生成中文语音 wav，无肖像，可入库
  samples/                  # 队员自采素材的本地放置说明，不强制入库
  tools/                    # 便携 FFmpeg 等本地工具，不入库（写入 .gitignore）
  docs/
    schema/
      shots.schema.json
      timeline.schema.json
      patch.schema.json
      report.schema.json
    phase-reports/
      STATUS.md
    LIMITATIONS.md          # P10 再写全，之前可列已知限制
    PRIVACY.md              # P8 补全
  src/
    ingest/
    analyze/
    plan/
    edit/
    render/
    api/
  web/                      # P8 才建
  android/                  # P9 才建
  tests/
  scripts/
    make_fixtures.py        # 正式入口（跨平台，subprocess 调 ffmpeg）
    make_fixtures.sh        # 可保留，改为调用上述 Python，不强制删除
    run_phase.py            # 可选
```

语言与依赖（不要无故更换）：

| 用途 | 选型 | 链接 | 许可证 | 理由 |
|---|---|---|---|---|
| 语言 | Python 3.11+ | — | — | 与切分 / ASR / FastAPI 一致 |
| 转码渲染 | FFmpeg 6+（命令行调用） | https://ffmpeg.org/ | LGPL/GPL，须披露 | 可复现、可控。解析顺序：`tools/ffmpeg/` → 系统 PATH |
| 镜头切分 | PySceneDetect（`detect-adaptive`） | https://github.com/Breakthrough/PySceneDetect | BSD-3-Clause | 先转 CFR 再切，许可证友好 |
| 中文转写 | FunASR（`paraformer-zh` + `fsmn-vad` + `ct-punc`） | https://github.com/modelscope/FunASR | Apache-2.0 / 部分 MIT | 中文句级时间戳通常优于 Whisper |
| 转写备份 | whisper.cpp 或 openai-whisper，仅 fallback | https://github.com/ggerganov/whisper.cpp | MIT | 无 FunASR 时的离线兜底 |
| 预处理静音 | auto-editor，仅 ingest | https://github.com/WyattBlue/auto-editor | Unlicense / MIT | 必须写回时间映射，否则不做 |
| 夹具语音 | edge-tts 或系统 TTS / 预生成 wav | — | 各组件条款 | 只要是中文语音，禁止正弦波当 ASR 输入 |
| API | FastAPI | https://github.com/fastapi/fastapi | MIT | 薄接口，便于验收 |
| 校验 | Pydantic v2 + JSON Schema | — | — | 挡住模型胡写时间线 |
| 测试 | pytest | — | MIT | 每阶段一条命令验收 |
| 画面打标 | 通义千问 VL 或同类 API | 以平台文档为准 | 服务商条款 | 闭集标签；无 Key 用规则桩 |
| 排粗剪 / 理解改稿 | 兼容函数调用的 LLM API | — | 服务商条款 | 必须过 Schema，失败走规则兜底 |

`.env.example` 列出：`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`VLM_API_KEY`、`VLM_BASE_URL`、`VLM_MODEL`、`ASR_DEVICE=cpu`。密钥不得入库。

**FFmpeg 解析**：全仓库（脚本、ingest、render、测试）通过同一辅助函数解析可执行文件，顺序为 `tools/ffmpeg/ffmpeg`（及同目录 `ffprobe`）→ 系统 PATH。两者都没有时，测试可用 `pytest.mark.skipif` 并写明原因；**有便携版时不得跳过**。

新脚本一律用 Python 实现，便于 Windows 环境直接跑。已有的 `.sh` 可保留为薄包装，不禁止、不作为正式验收入口。

### 1.1 命令行约定（参数名与验收命令一字不差）

每个 `src.<module>` 目录必须有 `__main__.py`，保证 `python -m src.xxx` 可运行。

| 命令 | 参数 | 说明 |
|---|---|---|
| `python -m src.ingest` | `--project <id> --inputs <f1> <f2> ...` 或 `--inputs-from fixtures/sources.json` | 二者至少一种；批量导入优先用清单，避免 shell 通配在 Windows 失效 |
| `python -m src.analyze` | `--project <id> [--tagger stub\|vlm\|off]` | 默认 `stub`；`off` 只切镜转写不打标。禁止 `--skip-vlm` |
| `python -m src.plan` | `--project <id> --engine rules\|agent [--anchors S1#01,S2#01]` | |
| `python -m src.edit` | `preview\|apply\|rollback\|nlp --project <id> [--patch <f>] [--to-rev N] [--text "..."]` | |
| `python -m src.render` | `--project <id> [--rev N] [--timeline <path>] [--full\|--partial] [--out <path>]` | `--rev` 优先；`--timeline` 仅用于调试覆盖 |

---

## 2. 核心数据结构（P0 已定初稿；P0.1 升到 version 2，之后只许扩展、不许改义）

### 2.1 项目角色表（多人场景的根数据）

每个项目必须有 `cast`。fixture 固定为 6 人：`PersonA` … `PersonF`。

```json
{
  "project_id": "p_fixture_001",
  "scene": "graduation",
  "mode": "collaborative",
  "cast": [
    {"person_id": "PersonA", "display": "PersonA", "role": "contributor"},
    {"person_id": "PersonB", "display": "PersonB", "role": "contributor"},
    {"person_id": "PersonC", "display": "PersonC", "role": "contributor"},
    {"person_id": "PersonD", "display": "PersonD", "role": "contributor"},
    {"person_id": "PersonE", "display": "PersonE", "role": "contributor"},
    {"person_id": "PersonF", "display": "PersonF", "role": "contributor"}
  ]
}
```

每段源视频必须有 `contributed_by`（拍摄 / 提交者）。镜头上的出镜者放在 `tags.who`（可多人）。拍摄者与出镜者可以不同，**禁止把 `contributed_by` 默认为出镜者**，除非明确是 fixture 桩并写了 `who_source=stub`。

`who_source`：默认为整镜单一来源字符串 `manual` | `filename` | `vlm` | `stub`。若一镜多人且来源不同，允许对象形式 `{"PersonA": "manual", "PersonB": "vlm"}`。不允许发明 cast 之外的人名。

### 2.2 `shots.json`

```json
{
  "version": 2,
  "project_id": "p_fixture_001",
  "sources": [
    {
      "sid": "S1a",
      "path": "data/p_fixture_001/work/S1a.mp4",
      "proxy": "data/p_fixture_001/proxy/S1a_540p.mp4",
      "audio": "data/p_fixture_001/audio/S1a.wav",
      "duration": 10.0,
      "fps": 30,
      "width": 1920,
      "height": 1080,
      "contributed_by": "PersonA"
    }
  ],
  "shots": [
    {
      "shot_id": "S1a#01",
      "sid": "S1a",
      "start": 0.0,
      "end": 10.0,
      "keyframe": "data/p_fixture_001/kf/S1a#01.jpg",
      "asr": {"text": "我们毕业了", "segments": [{"start": 1.0, "end": 3.0, "text": "我们毕业了"}]},
      "tags": {
        "who": ["PersonA"],
        "who_source": "stub",
        "where": ["户外"],
        "what": ["人群"],
        "emotion": ["轻松"],
        "usable": 0.86
      }
    }
  ]
}
```

闭集标签（未知一律 `其他`，禁止自由造词）：

- `where`：教室、食堂、操场、图书馆、宿舍、户外、礼堂、其他
- `what`：上课、排队、用餐、运动、讨论、行走、空镜、人群、发言、不可用、其他
- `emotion`：轻松、紧张、热闹、安静、其他
- `usable`：0.0–1.0
- `who`：只能是该项目 `cast` 中的 `person_id`；未标注则为 `[]`，不要用贡献者冒充
- `contributed_by` **不在 shot 上重复存储**；通过 `sid` 追溯到 `sources[]`，且必须非空

### 2.3 时间线 JSON

```json
{
  "version": 2,
  "rev": 1,
  "project_id": "p_fixture_001",
  "target": {
    "w": 1920, "h": 1080, "fps": 30, "sar": "1:1",
    "audio": {"codec": "aac", "rate": 48000, "ch": 2}
  },
  "timeline": {
    "video": [
      {
        "clip_id": "c1",
        "shot_id": "S1a#01",
        "in": 0.5,
        "out": 6.0,
        "transition": {"type": "none"},
        "why": {
          "role": "保证采用 PersonA 贡献的开场镜头",
          "based_on": ["source:contributed_by", "asr:S1a#01:0", "fairness:min_contributor_coverage"],
          "confidence": 0.72
        }
      }
    ],
    "narration": [
      {"narration_id": "n1", "at": "c1", "text": "毕业纪念的开场", "tts": null, "duck_db": -12}
    ]
  },
  "rights": {
    "sources": ["自采或fixture，按源标注贡献者"],
    "faces": "演示素材需授权；fixture 无真实人脸",
    "ai_assist": ["镜头筛选", "旁白草稿", "时间线编排"]
  }
}
```

规则：

- `clip_id` **只用于 video track**，稳定，不因重排而把同一 id 用到不同语义片段。
- 旁白用 `narration_id`，用 `at` 指向所属 `clip_id`。
- 补丁用 `target_id` + `target_kind`（`clip` | `narration`）寻址，禁止只靠一个叫 `clip_id` 的字段同时指两种对象。
- `in` / `out` 必须落在对应 shot 的 `[start, end]` 内，且 `out > in`。
- `why` **必填**。不允许写成「AI 认为重要」这种空话，必须能追溯到 `based_on` 中的具体依据。
- 每次成功修改 `rev + 1`，旧版本保留，可回滚。
- **不要把 `coverage` / 旧名 `screen_time` 当作可手写的权威字段写入时间线。** 预告、API、导出时按当前时间线与 shots **现场计算**。若为方便缓存进 JSON，必须带 `"derived": true`，加载时强制重算，不一致即报错。

`coverage` 计算结构（API / 预告 / 测试用，不是手写源）：

```json
{
  "coverage": [
    {
      "person_id": "PersonA",
      "contributed_seconds": 12.0,
      "contributed_clip_ids": ["c1", "c2"],
      "appeared_seconds": 5.5,
      "appeared_clip_ids": ["c1"]
    }
  ]
}
```

- `contributed_seconds`：其贡献素材被采用的时长，系统必算。
- `appeared_seconds`：按 `tags.who` 累计的出镜时长。整项目无人标注时可为 `null`（不要用 0 假装「都没出镜」），并在报告中说明。

### 2.4 补丁与预告

`op` 枚举：`replace_shot` | `trim_clip` | `delete_clip` | `set_narration` | `reorder`。

补丁对象：

```json
{
  "op": "trim_clip",
  "target_id": "c1",
  "target_kind": "clip",
  "in": 0.5,
  "out": 4.0,
  "reason": "只保留有效对白",
  "constraints": {"forbid_drop": []}
}
```

| op | 必填 | 可选 | 越界 / 级联 |
|---|---|---|---|
| `trim_clip` | `target_id`(clip), `in`, `out` | `reason`, `constraints` | `in<out`；超出 shot 边界 → 截断 + `warnings[]`；`out<=in` → 报错 |
| `replace_shot` | `target_id`(clip), `shot_id` | `in`, `out`, `constraints` | 未给 `in/out` → 取新 shot 的 `[start, min(start+6, end)]`；越界 → 截断 + warning |
| `delete_clip` | `target_id`(clip) | `reason`, `constraints` | 级联删除 `at == target_id` 的 narration，级联项进入 dirty |
| `set_narration` | `target_id` + `target_kind`（clip 或 narration） | `text`, `tts`, `duck_db` | 目标 clip 无 narration → 新建并分配 `narration_id` |
| `reorder` | `clip_ids`（完整顺序数组） | `reason` | 必须与现有集合完全一致；缺失 / 多余 / 重复 → 报错，不部分写入 |

统一返回：

```json
{
  "timeline": {},
  "rev": 2,
  "dirty_clip_ids": ["c1"],
  "dirty_narration_ids": [],
  "delta_seconds": -1.4,
  "preview_text": "将改动 1 个片段，成片时长 -1.4 秒；PersonC 贡献时长 8.0→6.6 秒，无人被完全去掉。",
  "coverage_diff": [
    {"person_id": "PersonC", "contributed_before": 8.0, "contributed_after": 6.6, "appeared_before": 8.0, "appeared_after": 6.6}
  ],
  "dropped_contributors": [],
  "dropped_appearances": [],
  "warnings": []
}
```

规则：

- 某人的 `contributed_seconds` 将变为 0，必须进入 `dropped_contributors`，并在 `warnings` 里用中文写清。
- 若项目已有出镜标注，出镜时长将变为 0 的人进入 `dropped_appearances`，同样警告。
- 默认**不拦截**（协作里可以故意删，但必须看得见）。若 `constraints.forbid_drop` 列出某人，则该补丁在其贡献者覆盖（或已标注出镜）归零时**拒绝应用**并报错。
- 旧字段名 `screen_time` / `screen_time_diff` / `dropped_people` 不得再作为接口字段；测试与 API 一律用本节名称。

---

## 3. 分阶段任务

### 3.0 工期预算与并行文档轨道（指导，不是代码验收）

合计编码约 29 人日，加上文档、拍摄、调试，硬上限按 **45 人日** 控制。超时走降级，不要靠放宽 Schema 混过去。计划书是初赛必交材料；赛题 3 还要求可运行原型，评分里的软件技术与工程质量分仍然存在。**不要把「初赛 60 分不看代码」当作执行策略。**

| 阶段 | 人日 | 超时降级 |
|---|---|---|
| P0 | 已通过 | — |
| P0.1 | 1 | 语音夹具与 EXPECTED、Schema 必须完成；8 段若来不及，先 6 段 + 中文语音，但 P5 前必须补「同一人两段」 |
| P1 | 2 | 不做 auto-editor（已允许） |
| P2 | 3 | 放弃「停顿补切」，只用 adaptive + 滑窗 |
| P3 | 2 | 只用规则桩，VLM 延后 |
| P4 | 3 | 旁白只出 SRT，不烧字幕；片尾说明卡仍建议保留 |
| P5 | 2 | 至少做完 `trim_clip` / `delete_clip` / `set_narration` |
| P6 | 2 | 必须做复用；耗时对照表可简化但要记录 |
| P7 | 4 | 只用规则 + 锚点半自动（提前进降级路径） |
| P8 | 4 | 可降为同步任务；不要默认砍掉回滚 |
| P9 | 2 | 模拟器验收代替真机 |
| P10 | 4 | 案例至少 2 个、试用至少 3 人（含 P6 后已做的） |

并行文档轨道（每周固定半天，由队员做，不占编码验收）：

| 周 | 工程 | 文档 / 人工 |
|---|---|---|
| W1 | P0.1、P1 | 定指导教师、问卷与深访（记录方法与日期，不把「50 份」写成硬验收） |
| W2 | P2、P3 | 计划书「项目概述」定稿 |
| W3 | P4 | 「技术方案」架构图 + 功能清单 |
| W4 | P5、P6 | 「项目计划」可行性 + 排期；**W4 末判定线**（60–90s 成片结构能否看，否则改半自动） |
| W5 | P7 | P6 通过后即可做第一轮试用（fixture 也可问「看得懂 why 吗」），不必等 P10 |
| W6 | P7 收尾 / P8 | 性能对照、复用边界表 |
| W7 | P8、P9 | 演示脚本 v1、匿名自检清单 |
| W8 | P10 | 统稿、签章、建议 **2027-01-12 前上传**（正式截止 2027-01-15 18:00 北京时间） |

---

### P0 · 工程骨架与「6 人素材」可复现夹具（已通过，不要重做）

**状态**：2026-11-17 已通过。交付包括：`pip install -e ".[dev]"`、当时的 `make_fixtures.sh` 生成 S1–S6 + `cast.json`、pytest 14 passed、Schema 初稿、`docs/phase-reports/P00.md`。本机可用仓库内便携 FFmpeg（`tools/ffmpeg/`，不入库）。

**本阶段不要推倒重来。** 夹具音频、8 段扩展、Schema version 2、Python 入口，全部放到 **P0.1**。

---

### P0.1 · 夹具与 Schema 增量补丁（当前应做，通过后再开 P1）

**目标**：在不推翻 P0 仓库骨架的前提下，让夹具能通过后续 ASR / 公平 / 预告验收，并把 v2.1 的 Schema 与命令约定落地。

**理由**：正弦波产不出 ASR 文本，P2 会假失败；`clip_id` 若同时用于旁白，P5 会删错对象；没有 `EXPECTED.md`，P2/P3 的「预期」会对不上。这些必须在写 ingest 之前补上。

**要做**：

1. 新增 `scripts/make_fixtures.py` 为正式入口（`subprocess` 调用解析到的 ffmpeg/ffprobe）。已有 `.sh` 可改为调用它，不强制删除。脚本须幂等。
2. 重新生成夹具（可覆盖 P0 的 S1–S6 文件名），并写出 `fixtures/sources.json`、`fixtures/cast.json`、`fixtures/EXPECTED.md`：
   - **8 段**：`S1a` / `S1b`（PersonA 两段）、`S2a` / `S2b`（PersonB 两段，其中 **S2b 全程无语音**）、`S3`–`S6` 各 1 段（PersonC–F）。总时长约 50–60 秒。
   - 不同纯色背景；文字用 `drawtext` **全程常驻**（不做出现 / 闪烁 / 动画），并在 EXPECTED 注明「文字常驻不产生额外切点」。无真实人脸。
   - 至少 4 段有**中文语音**（edge-tts、系统 TTS 或 `fixtures/_tts/*.wav`）。短句示例：「我们毕业了」「这是最后一天」。**禁止使用正弦波 / 白噪声作为语音轨。**
   - 至少 2 段含 ≥2 秒静音；S2b 与 S6 用于验证 `asr.text` 为空时不报错。
   - 1 段用 **24fps** 导出（验证归一化到 30fps）；1 段用 **1080×1920 竖版**（验证 scale+pad+setsar）。**不强制造真 VFR。**
3. Schema 升到 **version 2**：落实 §2 全部字段（`narration_id`、`target_id`/`target_kind`、`coverage` 为派生、`who_source` 允许字符串或对象、shot 不重复存 `contributed_by`）。旧测试跟着改，并在报告写明变更原因。
4. 落地 FFmpeg 统一解析函数。更新 P0 测试：新夹具数量、时长、音轨存在性（有语音的文件必须有非静音时段）、Schema 可加载。
5. 按下方模板写 `fixtures/EXPECTED.md`（可微调数字，但须与实际生成一致，并记录容差）。

`fixtures/EXPECTED.md` 必须包含：

```markdown
# fixtures 预期清单（P2/P3 验收引用此文件）

## 文件与贡献者
| 文件 | 时长 | fps | 分辨率 | 音频 | 贡献者 | 内容 |
|---|---|---|---|---|---|---|
| S1a.mp4 | 10.0 | 30 | 1280x720 | 中文语音 1.0–4.0，可含尾部静音 | PersonA | 户外色块，文字常驻 |
| S1b.mp4 | 8.0 | 30 | 1280x720 | 中文语音 1.0–3.0 | PersonA | 户外第二段 |
| S2a.mp4 | 10.0 | 30 | 1280x720 | 中文语音，且含 ≥2s 静音 | PersonB | 礼堂色块 |
| S2b.mp4 | 8.0 | 30 | 1280x720 | 无语音 | PersonB | 测 asr 为空 |
| S3.mp4 | 8.0 | 30 | 1280x720 | 中文语音 | PersonC | 教室色块 |
| S4.mp4 | 8.0 | 24 | 1280x720 | 中文语音 | PersonD | 低帧率，验归一化 |
| S5.mp4 | 10.0 | 30 | 1080x1920 | 中文语音 | PersonE | 竖版，验 scale+pad+setsar |
| S6.mp4 | 10.0 | 30 | 1280x720 | 静音全程 | PersonF | 空镜 / 可用性偏低，仍须被贡献者覆盖规则看见 |

## 预期切点（秒，容差 ±0.4）
- 每段内部无额外切点（文字常驻，不产生内容跳变）
- 段与段之间由独立文件分隔，不拼接成单文件

## 故意缺失 / 边界
- S2b、S6 无语音 → asr.text 应为空，且不得报错
- 未提供「图书馆」场景 → 体检可列为缺失场景（P3）
- S5 竖版 → ingest 后画面应为 1920x1080 且 setsar=1
- S4 为 24fps → ingest 后 30fps
- PersonA / PersonB 各有两段，供 P5 测「删一段还剩一段」
```

**验收**：

```bash
python scripts/make_fixtures.py
ffprobe -hide_banner fixtures/S1a.mp4
pytest -q tests/test_p0_fixtures.py
```

通过标准：

- 恰好 8 个 fixture 视频 + `cast.json` + `sources.json` + `EXPECTED.md`，时长稳定（±0.1s）。
- 有语音的文件不是正弦波；EXPECTED 与 `ffprobe` 记录一致。
- Schema version 2 可被校验器加载。
- `docs/phase-reports/P00.1.md` 含命令输出与哈希；STATUS 将 P0.1 标为通过。P0 一行保持「通过」，不要改成失败。

**明确不做**：切镜头、模型、渲染、Web；不要重写已通过的工程骨架，除非为兼容本阶段所必需，并在报告写明。

---

### P1 · 导入与归一化（ingest）

**目标**：输入进入后得到三份派生，并保留 `contributed_by`。

**理由**：手机素材常见 HEVC、可变帧率、竖屏，直接切镜会碎或漏。先统一工作格式，分析与渲染才有同一时间基。贡献者字段必须从导入阶段就跟住。

**要做**：

1. 实现 `ingest.run(project_id, input_paths, cast=...) -> sources[]`。
2. 对每个输入：`ffprobe` 记录原始属性；生成并登记进 `ingest_manifest.json` 的三份派生：
   - `work/*.mp4`：CFR 30fps、H.264、yuv420p、全分辨率（竖版先 scale+pad 到 1920×1080，`setsar=1`）；
   - `proxy/*_540p.mp4`：540p 代理（scale+pad，`setsar=1`），与 work **同源时间基**；
   - `audio/*.wav`：**16kHz / mono / pcm_s16le**，供 ASR。
3. `contributed_by` 来源：显式参数，或 `fixtures/sources.json`，或文件名中的 `PersonX`。无法识别则失败并提示，不要默认为空。
4. auto-editor 若使用，必须输出 `time_map.json`（处理后时间 → 源时间）。映射做不对就**不要接 auto-editor**。

**验收**：

```bash
python -m src.ingest --project p_fixture_001 --inputs-from fixtures/sources.json
ffprobe -hide_banner data/p_fixture_001/proxy/S1a_540p.mp4
ffprobe -hide_banner data/p_fixture_001/audio/S1a.wav
pytest -q tests/test_p1_ingest.py
```

通过标准：

- 清单内每个源都有 `path`（work）/ `proxy` / `audio` / `duration` / `fps=30` / `contributed_by`。
- S4 ingest 后为 30fps；S5 ingest 后为 1920×1080 且 setsar=1。
- wav 为 16kHz 单声道 pcm_s16le。
- 报告附 FFmpeg 命令原文（命令行调用，非静态链进闭源二进制）。

**明确不做**：切镜头、ASR、Web。

---

### P2 · 切镜头 + 转写 → 尚无视觉标签的 `shots.json`

**目标**：对 ingest 后的文件整段分析，得到带时间戳的镜头和 ASR。本阶段不要把拍摄者写进出镜。

**理由**：底座必须先稳。整段转写再把句子挂到镜头上，才能保住源时间基。本阶段不引入 VLM。

**要做**（顺序不可颠倒）：

1. 在 **540p 代理**上跑 PySceneDetect `detect-adaptive`（快，时间基与 work 同源）。
2. 对 `audio/*.wav` 做**整段**转写（FunASR；无 GPU 用 CPU；装不上则 fallback 到 whisper，接口不变，报告写明）。
3. 镜头 >12 秒且内部有 ASR 句末停顿则再切。
4. 把句子按时间归属到镜头。
5. 若视频 >15 秒却切出 <2 镜，用 8–12 秒滑窗补切。规则写进注释和报告。
6. 每镜从 **`work.mp4`** 抽 1 张中点关键帧（保清晰度）。
7. 输出合法 `shots.json`。`tags.who` 默认 `[]`。仅 fixture 规则桩可按烧录文字填写并标明 `who_source=stub`；**不得把 `contributed_by` 当作出镜者写入 `who` 而不加声明。**

**验收**：

```bash
python -m src.analyze --project p_fixture_001 --tagger off
pytest -q tests/test_p2_analyze.py
```

通过标准：

- 报告引用 `fixtures/EXPECTED.md`，有「预期切点 vs 实际切点」对照（源边界处允许 ±0.4s；常驻文字不应制造额外切点）。
- 每个 shot 有 `shot_id`、`start`、`end`、存在的 `keyframe`；其 `sid` 可追溯到 `sources[].contributed_by` 且非空。
- 有中文语音的时段，对应镜头 `asr.text` 非空；S2b / S6 不报错且 `asr.text` 为空。
- 连续跑两次，边界差绝对值中位数 ≤0.1s。

**明确不做**：VLM 细标、Agent、导出成片。

---

### P3 · 闭集打标 + 含贡献者覆盖的体检报告

**目标**：补闭集标签；生成报告：废镜、缺失场景，以及 **6 人里谁的素材还没有可用镜头、谁贡献过少**。已标注出镜时，可附出镜覆盖，但不得把未标注当成系统识别结果。

**理由**：在多人场景里，体检的第一句应是「PersonE 还没有被采用的可用素材」。无 API Key 必须能靠桩跑通。标签只用于排序和报告，**不得直接单独决定最终剪辑**。

**要做**：

1. `tagger` 接口：输入关键帧 + 可选 ASR + cast。有 VLM Key 时只输出闭集词；失败重试 1 次，再失败标 `其他` 并降低 `usable`。`who` 若由 VLM 给出，必须在 cast 内，并设 `who_source=vlm`。VLM 的 `who` 只供内部参考，**真实项目的出镜结论仍以人工标注为准**，界面与材料不得写成「系统识别」。
2. 无 Key：规则桩。fixture 可按烧录文字填写 `who`，`who_source=stub`。CI 默认走桩，不依赖外网。
3. 报告 JSON + Markdown，至少包括：
   - 镜头总数、可用占比、低可用（usable<0.4）数量；
   - 每个 `person_id`：作为贡献者的可用镜头数与总时长（必给）；
   - `missing_people`：一个可用贡献镜头都没有的人；
   - `underrepresented`：有贡献镜头但可用总时长过低。阈值写进配置：**n≥5 用中位数的 50%；n<5 用均值的 50%**，两条都要可配，不要魔术数散落；
   - 已标注时，可附加出镜覆盖，字段名分开，避免和贡献者覆盖混用；
   - 一句中文补拍 / 补选建议，例如「PersonE 还没有可用的贡献镜头，建议补一段发言或合影」。
4. 按关键帧哈希缓存打标结果。

**验收**：

```bash
python -m src.analyze --project p_fixture_001 --tagger stub
pytest -q tests/test_p3_report.py
cat data/p_fixture_001/report.md
```

通过标准：

- 每条 shot 的 `who` 都在 cast 内（或为空），带合法 `who_source`。
- 故意做一个「只用部分源、缺少 PersonF 贡献」的测试项目时，报告的 `missing_people` 含 `PersonF`。
- 无外部 API 时测试全绿。
- 有 Key 的抽查（可选，写进报告，不进 CI）：抽 3 帧人工核对；报告不得出现「系统识别出镜」表述。

**明确不做**：生成时间线。

---

### P4 · 带贡献者覆盖约束的规则粗剪 + 第一次全量导出

**目标**：不靠 LLM，也能排出合法时间线并导出成片；在有可用镜头的前提下，**每位贡献者至少有一段被采用**；现场计算 `coverage`，写出 `rights.md`，并叠 3 秒说明卡。

**理由**：这是 W4 降级方案，也是 Agent 的兜底。必须先证明：公平约束是规则，不是模型「心情好才给人留镜头」。本阶段仍全量渲染，先打通「时间线 → 成片」。

**要做**：

1. `plan.rules_storyboard(shots, theme=scene)`：
   - 先为每位尚未覆盖的**贡献者**挑 1 条可用性最高的镜头（3–6 秒，不越界）；
   - 再按场景补开场 / 活动 / 收尾，避免同一人连续过长；
   - 每人至少一段做不到时（该贡献者确实没有可用镜头），时间线 `warnings` 写明，不得假装覆盖；
   - 每条 `why` 必须能引用 `source:contributed_by` 或 `fairness:min_contributor_coverage` 等真实依据；已标注出镜时也可引用 `tag:who`，但硬约束仍是贡献者覆盖；
   - 旁白可用短模板；暂无 TTS 可出 SRT 或烧简单字幕，报告说明。
2. Schema 校验失败则禁止导出。
3. 渲染：每 clip 先渲成参数一致的中间文件（统一 scale+pad、30fps、音频、固定 GOP），再 concat，不用会改总时长的 xfade。成片从 `work.mp4` 取材，不要用 540p 代理出成片。
4. 现场计算 `coverage`。导出 `rights.md`：贡献者、已标注的出镜者、AI 做了哪些事。
5. 导出时用 `drawtext` 叠约 3 秒说明卡（贡献者 / 已标注出镜 / 哪段是 AI 旁白 / 素材来源）。文字由 `rights` 渲染，不硬编码人名。

**验收**：

```bash
python -m src.plan --project p_fixture_001 --engine rules
python -m src.render --project p_fixture_001 --rev 1 --full
ffprobe -hide_banner data/p_fixture_001/out/rev1.mp4
pytest -q tests/test_p4_rules_render.py
```

通过标准：

- 对完整 6 人 fixture，6 人的 `contributed_seconds` 都 >0，且与 clip 实际时长一致（测试按时间线重算核对）。
- 时间线通过 Schema，每 clip 有非空 `why.based_on`；时间线文件中若出现 coverage，必为派生且与重算一致。
- `rev1.mp4` 可播放。时长比较：**每 clip 误差 ≤1 帧，总误差 ≤ clip 数 × 1 帧；比较总帧数而非粗秒数。**
- 同一时间线渲染两次，**以解码后内容哈希为硬判据**（忽略容器时间戳）：

```bash
v=$(ffmpeg -v error -i data/p_fixture_001/out/rev1.mp4 -map 0:v -f md5 -)
a=$(ffmpeg -v error -i data/p_fixture_001/out/rev1.mp4 -map 0:a -f md5 -)
```

  两次运行的 `v` 与 `a` 必须完全相同。若改用容器级 sha256，必须先加 `-fflags +bitexact -flags +bitexact -map_metadata -1` 并实测，未经实测不得写「哈希相同」。
- 有 `rights.md`，成片末尾有说明卡。

**明确不做**：LLM、PATCH、局部重渲、Web。

---

### P5 · 补丁、覆盖 diff 预告、版本回滚

**目标**：结构化改时间线，计算 dirty，预告时长变化和**每个人贡献 / 出镜如何变**，可回滚到任意 `rev`。

**理由**：多人协作里，预告的核心是「动了谁」，不只是「动了几秒」。版本历史是场景刚需。先做成纯函数，再接下一步自然语言。

**要做**：

1. 纯函数 `apply_patch(timeline, patch, shots, opts) -> {timeline, dirty_clip_ids, dirty_narration_ids, delta_seconds, preview_text, coverage_diff, dropped_contributors, dropped_appearances, warnings}`。字段以 §2.4 为准。
2. 支持表中全部 op；`reorder` 建议一并做完并测试。
3. 成功则把旧 JSON 存入 `versions/rev{n}.json`，`rev+1`。`rollback(rev)` 可恢复，恢复后现场重算 coverage。
4. `preview_text` 必须是中文，且包含贡献时长变化；已标注时同时说出镜变化。有人将被完全去掉时必须出现在对应 dropped 列表和警告里。
5. 非法补丁（越界、未知 id、`reorder` 集合不一致）报错，不部分写入。`forbid_drop` 触发时拒绝应用。

**验收**：

```bash
pytest -q tests/test_p5_patch.py
python -m src.edit preview --project p_fixture_001 --patch fixtures/patches/drop_personC.json
python -m src.edit apply   --project p_fixture_001 --patch fixtures/patches/trim_c1.json
python -m src.edit rollback --project p_fixture_001 --to-rev 1
```

通过标准：

- 固定补丁的 dirty、时长差、`coverage_diff`、dropped 列表与测试夹具完全一致。
- 专门用例 A：删除 PersonC **仅有的**那一段，预告必须列出该贡献者，回滚后其覆盖恢复。
- 专门用例 B：删除 PersonA 两段中的一段，PersonA **不得**进入 `dropped_contributors`。
- 回滚后与目标 rev 的规范化 JSON 一致（忽略派生 coverage）。
- 越界补丁与 `forbid_drop` 触发时非零退出，当前 rev 文件不变。

**明确不做**：本阶段不用 LLM 解析自然语言；不必重渲。

---

### P6 · 局部重渲 + 拼接

**目标**：`--partial` 只重渲 dirty 的中间文件，复用未改片段，再 concat。记录耗时与资源，与全量对比。

**理由**：演示要让人看见「改一处不必整片重来，其他人的镜头没有被重编码」。中间文件参数必须完全一致，否则 concat 会坏。

**要做**：

1. 中间文件名包含内容哈希：`hash(source_sha256[:8] + shot_id + in + out + target + renderer_version)`。未改则跳过。
2. 局部路径禁用 xfade。
3. `render_log.json` 至少包括：`rev`、`mode`、`renderer_version`、环境（ffmpeg 版本、os、python；cpu 能取则取）、每 clip 的 `rendered` / `cache_hit` / `ms` / `bytes`、`totals`（`clips` / `rendered` / `reused` / `ms` / `peak_rss_mb`）、`output`（`path` / `bytes` / `bitrate_kbps` / `duration` / `frames`）。
4. 对照：rev1 全量 → trim 后局部渲 rev2 → 再对 rev2 全量渲。比较总帧数：每 clip 误差 ≤1 帧，总误差 ≤ clip 数 × 1 帧。
5. 计时只记录。**禁止**测试写死必须快于某秒。

**验收**：

```bash
python -m src.render --project p_fixture_001 --rev 1 --full
python -m src.edit apply --project p_fixture_001 --patch fixtures/patches/trim_c1.json
python -m src.render --project p_fixture_001 --rev 2 --partial
python -m src.render --project p_fixture_001 --rev 2 --full --out data/p_fixture_001/out/rev2_full.mp4
pytest -q tests/test_p6_partial_render.py
```

通过标准：

- 日志显示未改 clip 的中间文件被复用（哈希不变），`reused` 与 `peak_rss_mb` 有值。
- 局部与全量按帧数对照通过。
- 报告含两次耗时。若局部不明显更快，写明原因（fixture 太短、冷启动等），不许改测试「制造」加速。

**明确不做**：UI、Android、TTS 精修。本阶段通过后，队员可先做一轮 3 人试用（问是否看得懂 why / 预告），不阻塞 P7 编码。

---

### P7 · Agent 出粗剪 + 自然语言改稿（必须能兜底）

**目标**：LLM 经受限工具生成合法时间线；一句中文变成 P5 补丁。Schema 失败重试 2 次，仍失败则 `engine=rules_fallback`。离线用桩，保证无 Key 可验收。

**理由**：这是「导演」层，也是最容易崩的地方，必须被 P4 规则包裹。模型只读写镜头清单和时间线，不许直接出视频，不许调任意 Shell。

**要做**：

1. 工具白名单：`list_shots`、`get_shot`、`get_coverage`、`propose_timeline`、`draft_narration`。禁止删文件、禁止任意命令。不要提供「识别出镜」工具。
2. 系统提示写明：多人毕业纪念 / 招新回顾、有可用镜头时每位贡献者至少一段、每 clip 必须有可追溯的 `why`、不得发明 shot_id 或 cast 外的人。
3. 自然语言改稿输出一个 PATCH。离线桩用规则解析至少这些指令：剪短某段、删除某段、改旁白、给某人补一段、不要剪掉某人（译为 `constraints.forbid_drop`，不是「写入偏好记忆」）。
4. 半自动开关本阶段就要有（不必做 UI）：

```bash
python -m src.plan --project p_fixture_001 --engine agent --anchors S1a#01,S2a#01,S3#01
```

用户指定 3–5 个锚点，系统只在锚点之间补镜头和旁白，贡献者覆盖约束仍然生效。

5. 模型输入输出记入 `data/.../llm_logs/`（去密钥、无人名校名）。每次会话结束把关键 prompt 与产出摘要导出到 `docs/ai-log/YYYYMMDD.md`（去密钥、去真名）——这是比赛可选材料，不作为本阶段硬验收失败理由。

**验收**：

```bash
pytest -q tests/test_p7_agent_offline.py
# 有 Key 时额外手工跑，写入报告：
python -m src.plan --project p_fixture_001 --engine agent
python -m src.edit nlp --project p_fixture_001 --text "不要剪掉 PersonE"
python -m src.edit nlp --project p_fixture_001 --text "把第一段剪短到三秒"
```

通过标准：

- 离线：固定中文指令产生与夹具一致的 PATCH；涉及不存在的人或 shot 被拒绝。
- 「不要剪掉 PersonE」在预告 / 应用后，PersonE 的 `contributed_seconds` 仍 >0；该指令须体现为约束，而不是改下次偏好。
- 注入非法 Schema 时必须 fallback，且仍得到合法时间线。
- 有 Key 的手工结果写入报告：若成片结构不像故事，注明建议改用半自动，不要放宽 Schema 蒙混。

**明确不做**：否决偏好学习、自动配乐、多版本成片、向量检索。

---

### P8 · FastAPI + 最小 Web 时间线（电脑端可演示闭环）

**目标**：浏览器走完：上传 fixture → 看体检（含谁缺失 / 谁过少）→ 看时间线、每人覆盖、每段 `why` → 改一处先出预告（含 coverage diff）→ 确认出片 → 回滚 → 下载成片和 `rights.md`。

**理由**：初赛要可运行原型。先做 Web，Android 才能薄。界面只服务这条闭环，不要做成专业剪辑器。

**要做**：

路由名称固定：

| 方法 | 路径 | 作用 |
|---|---|---|
| POST | `/projects` | 创建项目（含 scene、cast、可选 `mode=personal`） |
| POST | `/projects/{id}/media` | 上传并 ingest |
| POST | `/projects/{id}/analyze` | 异步，产出 shots + 报告 |
| POST | `/projects/{id}/storyboard` | `engine=rules\|agent`，可选 anchors |
| GET | `/projects/{id}` | 报告、时间线、rev、现场计算的 coverage |
| PATCH | `/projects/{id}/timeline` | 补丁；`confirm=false` 只预告 |
| POST | `/projects/{id}/timeline/nlp` | 自然语言 → 预告或应用 |
| POST | `/projects/{id}/render` | `partial` 或 `full` |
| GET | `/projects/{id}/render/{job}` | 进度与结果 |
| POST | `/projects/{id}/rollback` | 回到指定 rev |
| GET | `/projects/{id}/export` | 成片 + rights |
| DELETE | `/projects/{id}` | 删除项目及本地派生文件 |

最小前端必须能看见：贡献者覆盖表、已标注时的出镜表、`why`、预告文本（含谁被影响）、回滚、报告、成片播放。不要做复杂特效轨。长任务用 job id 轮询（超时才可降为同步，须在报告说明）。

补 `docs/PRIVACY.md`：演示与试用素材默认仅本地处理；项目可删除清理；若使用云端 LLM / VLM，须写明可能离开本机，并在 rights 中披露。不要把密钥或真实身份写入日志。

界面文案不得出现「系统识别出镜」。

**验收**：

```bash
pytest -q tests/test_p8_api.py
# 另附浏览器闭环手册验收，截图放到 docs/phase-reports/P08/
```

通过标准：

- API 测试覆盖：创建（6 人 cast）→ 上传 fixture → analyze → rules storyboard → 预告补丁（断言预告含 `coverage_diff`）→ apply → partial render → rollback → delete。
- 手册清单在报告中逐项勾选。界面无校名、真实姓名，无「系统识别出镜」。

**明确不做**：精致设计系统、登录、社交、实时共编。Android 放 P9。个人模式有入口即可，不必另做一套 UI。

---

### P9 · Android WebView 薄客户端

**目标**：Android 打开同一套界面，完成上传 / 看报告与覆盖表 / 看 why / 改一处 / 出片 / 回滚。可连接开发机或局域网服务端。

**理由**：官方要求手机端展示基于 Android。端侧只做交互，须在 README 和技术方案草稿中写明，避免被理解成端侧大模型。

**要做**：

1. 最小 Android 工程（Kotlin 或 Flutter 壳，选定后不要换），WebView 加载服务端页面。
2. 文件选择与上传；大文件失败要提示可改用电脑上传，禁止崩溃。
3. README 写清模拟器 / 真机如何指向本机服务（含 cleartext 配置）。
4. 技术方案草稿加一句：「端侧仅承担交互与文件选择，模型推理与渲染均在服务端」。

**验收**：报告附 4–6 张截图或录屏（打开、覆盖报告、why、预告、出片），写明系统版本。无真机可用模拟器，须写明。应用内无校名姓名。

**明确不做**：端侧推理、推送、登录、上架应用商店。

---

### P10 · 真实多人素材验收、演示冻结、材料齐套

**目标**：用队员组织的真实多人素材跑通至少 2 个项目（目标 3 个）；冻结演示步骤；整理开源边界表、性能对照、计划书可用附录。原则上不再加功能。

**理由**：fixture 只证明工程正确，不能证明场景成立。数字和录屏没出来之前，不要把创新点写成已证实的结论。

**要做**：

1. 6 位同学的真实素材在本地运行（不要把可识别人脸强制推进 git）。`samples/README.md` 说明放置方式。角色仍用代号，rights 标明需授权。
2. 由队员**手动**为镜头标注出镜者（约 20–40 段即可），`who_source=manual`。本项目的出镜结论只基于这些标注。
3. 至少 3 人试用（可计入 P6 之后已做的），匿名记录：能否看懂 why、预告里的覆盖 / 出镜变化是否有用、敢不敢改。
4. 按此脚本走一遍并**实测计时**（只记录，不作为必须达到的指标）：
   1. 导入多人素材，出示体检：谁的贡献还没有可用镜头 / 谁过少；
   2. 出粗剪，打开某镜 `why`，展示贡献者覆盖表；若已标注，再展示出镜表并说明数据来自人工标注；
   3. 先用一键成片工具（或录好的对照屏）说明「只想改一镜却整片重来或无法改」（对照须真实录制，不得演造功能；须注明软件版本与日期）；
   4. 在本系统用一句话改某段，先预告（含谁被影响）再执行；
   5. 局部出片，展示计时；
   6. 回滚；导出并打开授权说明与片尾说明卡。
5. 完善 `THIRD_PARTY_NOTICES.md` 与复用边界表（组件 / 许可证 / 用了什么 / 自研了什么）。
6. 写 `docs/LIMITATIONS.md`：5 分钟 / 60 镜、无配乐、无实时共编、无偏好学习、端侧不做推理、**系统不自动识别出镜**等。

**验收**：

- 至少 2 个真实项目能导出可播放成片，各有时间线、现场计算的 coverage、rights。
- 演示步骤有截图或录屏，计时为实测。材料口径与 §0.1 一致。
- 复用边界表完整。无未在 LIMITATIONS 中声明的崩溃。
- 全仓库检索无校名、真名、学号、实验室名；`git log --format='%an <%ae>'` 无真实姓名与学校邮箱。

**明确不做**：开新功能。若必须改范围，先改本任务书并写明原因。

---

## 4. 阶段报告模板（必须用）

复制为 `docs/phase-reports/PXX.md`：

```markdown
# PXX 阶段报告
日期：
执行者：Cursor / 队员代号
代码提交：<git commit hash>

## 本阶段目标（摘自任务书）

## 实际改动
- 文件列表
- 对外接口是否变化（无 / 有，说明）

## 验收命令与结果
（粘贴命令和关键输出）

## 是否通过
通过 / 不通过

## 理由与偏差
- 按任务书做了什么
- 哪里与任务书不同，为什么
- 风险或下一阶段要注意什么

## 人工复查清单
- [ ] 未引入禁止依赖
- [ ] 未把模型放到端侧
- [ ] 时间基仍是源视频
- [ ] 无真实校名 / 姓名；git 作者为匿名代号
- [ ] 贡献者覆盖与时间线一致（P4 起，测试重算）
- [ ] 出镜统计仅在已标注或 fixture 桩时核对，材料无「系统识别出镜」
- [ ] 预告能反映谁的贡献或出镜被去掉（P5 起）
- [ ] Schema / 测试已更新
```

`docs/phase-reports/STATUS.md` 维持一表：阶段、状态（未开始 / 进行中 / 通过 / 失败）、日期、commit。P0 已通过应保留；P0.1 单独一行。

---

## 5. 复查时重点看什么

1. 有没有跳阶段，尤其是没做 P4 规则导出就写 Agent，或没做 P0.1 就开 P1。
2. auto-editor 是否漏进渲染链。
3. 时间线能否脱离模型、只靠 FFmpeg 出片。
4. dirty 是否真的少渲，还是名义局部、实际全量。
5. `why` 是否空洞；`coverage` 是否与真实 clip 一致（贡献时长必对；出镜时长仅在已标注时对）。
6. 删除某人唯一贡献片段时，预告是否明确警告；删同一人两段中的一段时是否误报去掉。
7. 许可证与 `THIRD_PARTY_NOTICES.md` 是否同步。
8. 无 API Key、Schema 失败、非法补丁、渲染失败时是否明确报错而不是挂死。
9. 材料与 README 是否出现「系统识别出镜」或未实测耗时断言。

---

## 6. 建议的开工指令（直接贴给 Cursor）

```text
请严格按仓库根目录《CURSOR实现任务书-可溯剪辑-分阶段可验证.md》执行。
P0 已通过，不要推倒重做。现在只做 P0.1（夹具与 Schema 增量补丁）。
完成后按模板写 docs/phase-reports/P00.1.md，把验收命令和结果写进报告。
未通过不要开始 P1。不要扩大范围，不要使用「逐帧可控」这个名字。
```

之后把「P0.1」换成当前阶段即可。失败时只修该阶段，不要顺便重构其他模块。

---

## 7. 与人的分工边界（Cursor 不要越权）

Cursor 可以做：在已有仓库上补夹具与 Schema、写各模块与测试、写阶段报告草稿、做 Web 与 Android 壳。

必须由队员做、不许用假数据冒充完成：

- 锁定最终场景文案（毕业纪念或招新回顾，只能选一个写进材料）；
- 真实多人拍摄与出镜授权；
- 真实素材的出镜人工标注；
- 问卷、访谈、试用记录；
- 指导教师签章、官网报名、计划书终稿（口径须与本任务书一致，不得写「系统识别出镜」或「否决后下次不再这么剪」）；
- 对「成片像不像故事」的主观判定；
- 竞品对照录屏必须来自真实软件实测，并注明软件版本与日期；
- 演示和计划书里的耗时数字必须来自实测。

现在从 P0.1 开始。
