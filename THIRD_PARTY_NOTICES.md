# 第三方声明

本文件列出本仓库直接依赖与运行时关键组件。新增依赖须同步更新本文件与 `docs/REUSE_BOUNDARY.md`。  
优先 MIT / Apache-2.0 / BSD；**不引入 AGPL**。

## 运行时 / 库

| 组件 | 用途 | 许可证 | 来源 |
|---|---|---|---|
| FFmpeg | 转码、抽音、渲染、夹具生成（CLI 调用） | LGPL/GPL（依构建变体；须披露） | https://ffmpeg.org/ |
| PySceneDetect（含 OpenCV 依赖） | 540p 代理镜头切分（detect-adaptive） | BSD-3-Clause（OpenCV 另循其许可证） | https://github.com/Breakthrough/PySceneDetect |
| openai-whisper | 中文转写 fallback | MIT | https://github.com/openai/whisper |
| FunASR（可选 extras `asr-funasr`） | 中文转写首选 | Apache-2.0 等 | https://github.com/modelscope/FunASR |
| FastAPI | HTTP API | MIT | https://github.com/fastapi/fastapi |
| Uvicorn | ASGI 服务器 | BSD-3-Clause | https://www.uvicorn.org/ |
| Starlette | FastAPI 底层（随 FastAPI） | BSD-3-Clause | https://www.starlette.io/ |
| python-multipart | 上传表单解析 | Apache-2.0 | https://github.com/Kludex/python-multipart |
| httpx | API 测试客户端 | BSD-3-Clause | https://www.python-httpx.org/ |
| Pydantic v2 | 数据模型 | MIT | https://docs.pydantic.dev/ |
| jsonschema | Schema 校验 | MIT | https://github.com/python-jsonschema/jsonschema |
| pytest（dev） | 阶段验收测试 | MIT | https://docs.pytest.org/ |
| edge-tts（可选 fixtures） | 夹具中文语音 | MIT | https://github.com/rany2/edge-tts |
| AndroidX Core / AppCompat / Activity | Android WebView 壳 | Apache-2.0 | https://developer.android.com/jetpack |
| Material Components（Android） | 壳主题与按钮 | Apache-2.0 | https://github.com/material-components/material-components-android |

## 可选云服务（有 Key 时）

| 服务 | 用途 | 条款 |
|---|---|---|
| 兼容 OpenAI 的 LLM API | Agent 排片 / 改稿（经工具白名单） | 以服务商文档为准；内容可能离开本机 |
| 通义千问 VL 或同类 VLM | 闭集画面打标 | 以服务商文档为准；无 Key 用 stub |

密钥仅环境变量 / `.env`，不得入库；`llm_logs` 须脱敏。

## 明确未引入或受限

| 组件 | 状态 |
|---|---|
| auto-editor | **未引入**；若引入仅限 ingest，禁止进最终渲染链 |
| 人脸识别 SDK | **不使用** |
| AGPL 依赖 | **禁止** |

## 口径

- 贡献者覆盖由系统根据 `contributed_by` 计算。
- 出镜依赖人工标注或 fixture 桩，**非**人脸识别。
