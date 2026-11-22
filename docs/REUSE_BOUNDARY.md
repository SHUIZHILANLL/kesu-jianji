# 开源复用边界表

组件 / 许可证 / **用了什么** / **自研了什么**。与 `THIRD_PARTY_NOTICES.md` 同步维护。  
不整仓 fork OpenChatCut、StoryToolkitAI、FunClip、autocut、MoneyPrinterTurbo、ShortGPT 等作为作品主体。

| 组件 | 许可证 | 用了什么 | 自研了什么 |
|---|---|---|---|
| FFmpeg（CLI） | LGPL/GPL（依构建） | 转码、抽音、中间片、concat、说明卡 drawtext、ffprobe | 调用封装、内容哈希缓存、局部重渲策略、rights/说明卡文案拼装 |
| PySceneDetect | BSD-3-Clause | 代理轨 `detect-adaptive` 切镜 | 源时间基对齐、与 ASR/长镜补切的管线编排 |
| openai-whisper | MIT | 中文转写 fallback | 引擎选择与静音短路、写入 shots 的字段约定 |
| FunASR（可选） | Apache-2.0 等 | 中文转写首选 | 同上，接入层自研 |
| FastAPI / Uvicorn / Starlette | MIT | HTTP API、静态页托管、job 轮询壳 | 路由与项目/补丁/渲染业务编排 |
| Pydantic / jsonschema | MIT | 请求与 Schema 校验 | timeline / patch / shots / report 的 schema 与校验时机 |
| pytest / httpx | MIT | 阶段验收测试 | 各 `tests/test_p*.py` 用例 |
| edge-tts / 系统 TTS | MIT / 系统条款 | 仅夹具语音生成 | `scripts/make_fixtures.py` 与 EXPECTED 约定 |
| AndroidX / Material（app 壳） | Apache-2.0 | WebView Activity、文件选择器 | 服务地址、cleartext、上传失败提示、加载同一套 Web |
| 通义等 VLM / LLM API（可选） | 服务商条款 | 闭集打标 / Agent 工具循环（有 Key 时） | 工具白名单、Schema 重试、`rules_fallback`、离线 NLP 规则桩 |
| auto-editor | Unlicense/MIT | **未引入**；若引入仅限 ingest | 时间映射约束（禁止进渲染链） |

## 自研核心（摘要）

- 贡献者覆盖现场计算与公平约束粗剪（`src/plan`）
- 补丁 / coverage_diff 预告 / 回滚（`src/edit`）
- 内容哈希局部重渲（`src/render`）
- 可溯 why、rights、说明卡
- Web 闭环与 Android WebView 薄客户端

## 口径

- 贡献者覆盖：系统计算。  
- 出镜：人工标注（演示为代号确认）；**不是**人脸识别产品。
