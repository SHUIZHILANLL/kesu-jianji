# samples · 真实多人素材本地放置说明

本目录只放**队员自采**的多人素材与标注说明。  
`fixtures/` 是工程夹具，**不能**当作真实案例写进计划书或答辩结论。

## 硬规则

1. 可识别人脸 / 真人素材**不要强制入库**（默认不提交 git）。
2. 角色一律用 `PersonA` … `PersonF` 代号；文件名、NOTES、rights **禁止**真实姓名、学号、校名、实验室名。
3. 出镜须**人工标注**，`who_source=manual`。本项目的出镜结论只基于这些标注（或 fixture 上的 stub），系统不自动辨认出镜。
4. `rights` / 导出说明卡须标明素材需授权。

## 建议目录布局

```
samples/
  README.md                 # 本说明
  .gitignore                # 忽略 raw 视频与可识别人脸
  p_real_001/               # 真实项目 1（本地）
    NOTES.md                # 授权、拍摄备注（只用代号）
    sources.json            # 可选：sid / path / contributed_by
    cast.json               # 6 人代号 cast
    raw/
      PersonA_01.mp4
      PersonB_01.mp4
      ...
    annotations/
      who_manual.json       # shot_id → who[]，who_source=manual
  p_real_002/
    ...
  p_real_003/               # 目标第 3 个（可选）
```

## 导入方式

在仓库根目录（服务端本机路径）：

```bash
# CLI
python -m src.ingest --project p_real_001 --inputs-from samples/p_real_001/sources.json
# 或
python -m src.ingest --project p_real_001 --inputs samples/p_real_001/raw/*.mp4 --contributor S1=PersonA

python -m src.analyze --project p_real_001 --tagger off
# 人工标注 who 后，再合并进 shots.json，并设 who_source=manual
python -m src.plan --project p_real_001 --engine rules
python -m src.render --project p_real_001 --rev 1 --full
```

Web / Android：先 `python -m src.api --host 0.0.0.0 --port 8000`，创建同名项目后上传或本机清单 ingest。

## sources.json 最小字段

```json
{
  "project_id": "p_real_001",
  "scene": "graduation",
  "mode": "collaborative",
  "sources": [
    {
      "sid": "S1",
      "path": "samples/p_real_001/raw/PersonA_01.mp4",
      "contributed_by": "PersonA"
    }
  ]
}
```

## 出镜人工标注（约 20–40 段即可）

队员在切镜之后，为镜头填写 `tags.who`（可多人）与：

```json
"who_source": "manual"
```

多人来源不同时可用对象形式：`{"PersonA": "manual", "PersonB": "manual"}`。  
禁止把 `contributed_by` 默认为出镜者。

## NOTES.md 模板（复制到各项目）

```markdown
# p_real_001 备注
- 场景：graduation（班级毕业纪念）
- 贡献者代号：PersonA … PersonF
- 授权：已获参与者素材使用许可（答辩出示，不入库真名）
- 出镜：人工标注，who_source=manual
- 禁止入库：raw 下可识别人脸原片
```
