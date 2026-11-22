# 可溯剪辑

> 日常操作、协作分工、常见故障：见 [docs/WORKFLOW.md](docs/WORKFLOW.md)

本系统把 AI 粗剪当成可溯、可预告、可回退的草稿，而不是一次性成片。面向多人素材：改动必须能看出动了谁，不同意可以回滚。

面向多人素材的协作粗剪。AI 剪完，要能查凭什么这么剪，能改，改前能预告，改完能回退。

**口径**：贡献者覆盖由系统根据 `contributed_by` 计算；出镜者由人工标注（演示项目为 6 人手动确认 / fixture 规则桩）。禁止写成「系统能识别出镜」。

## 场景

默认场景：`graduation`（班级毕业纪念）。配置见 `theme.scene`。

## 环境

- Python 3.11+
- FFmpeg 6+（解析顺序：`tools/ffmpeg/` → 系统 PATH）

## 安装

```bash
python -m pip install -e ".[dev]"
# 首次生成中文语音夹具（若 fixtures/_tts 尚无 wav）
python -m pip install -e ".[fixtures]"
```

## 生成可复现夹具（P0.1）

```bash
python scripts/make_fixtures.py
ffprobe -hide_banner fixtures/S1a.mp4
pytest -q tests/test_p0_fixtures.py
```

## Web / API（P8）

```bash
python -m src.api --host 0.0.0.0 --port 8000
# 浏览器打开 http://127.0.0.1:8000/
```

## Android 薄客户端（P9）

Kotlin WebView 壳，加载上述服务端页面。  
**端侧仅承担交互与文件选择，模型推理与渲染均在服务端。**

- 说明与 cleartext / 模拟器 / 真机连接：见 [`android/README.md`](android/README.md)
- 技术方案草稿：见 [`docs/TECH_DESIGN.md`](docs/TECH_DESIGN.md)

模拟器默认地址：`http://10.0.2.2:8000/`。真机填电脑局域网 IP。

```bash
cd android
.\gradlew.bat :app:installDebug
```

## 目录

见 `CURSOR实现任务书-可溯剪辑-分阶段可验证.md`。

## 第三方与边界

- 第三方声明：`THIRD_PARTY_NOTICES.md`
- 开源复用边界表：`docs/REUSE_BOUNDARY.md`
- 已知限制：`docs/LIMITATIONS.md`
- 真实素材放置：`samples/README.md`（可识别人脸默认不入库）
- 演示脚本 / 性能记录稿：`docs/DEMO_SCRIPT.md`、`docs/PERF_NOTES.md`

## 隐私

见 `docs/PRIVACY.md`。
