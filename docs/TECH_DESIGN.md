# 技术方案草稿（可溯剪辑）

## 一句话架构

服务端完成导入、分析、排片、渲染；Web / Android 只做操作界面与文件选择。

**端侧仅承担交互与文件选择，模型推理与渲染均在服务端。**

## 模块

| 层 | 职责 |
|---|---|
| `src/ingest` | 归一化 work / proxy / audio |
| `src/analyze` | 切镜、转写、闭集打标、体检报告 |
| `src/plan` | rules / agent 粗剪（贡献者覆盖硬约束） |
| `src/edit` | 补丁、预告、回滚、NLP |
| `src/render` | 全量 / 局部渲染 |
| `src/api` + `web/` | FastAPI 与浏览器闭环 |
| `android/` | WebView 薄客户端（P9） |

## Android（P9）

- Kotlin WebView 加载服务端页面（模拟器 `10.0.2.2`，真机局域网 IP）。
- cleartext 仅用于开发演示 HTTP。
- 文件选择经 `WebChromeClient.onShowFileChooser`；大文件失败提示改用电脑上传。
- **不做**端侧推理、登录、推送、上架。

## 身份口径

- 贡献者覆盖：系统按 `contributed_by` 计算。
- 出镜：人工标注或 fixture 桩；禁止「系统识别出镜」。
