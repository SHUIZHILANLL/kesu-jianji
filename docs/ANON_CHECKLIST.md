# 仓库匿名自检清单

任务书：提交信息、注释、仓库名、素材文件名不得出现真实校名、队员姓名、学号、实验室名；git 作者用代号邮箱。

## 建议本地 git 配置（建仓后）

```bash
git config --local user.name "TeamA-Dev"
git config --local user.email "teama-dev@users.noreply.example"
```

勿把该配置写进全局 unless 队员自己决定；**不要**把真实姓名写进 commit。

## 检索命令

```bash
# 禁用产品词 / 错误口径（命中「禁止」论述本身除外，人工甄别）
rg -n "逐帧可控|系统能识别出镜|系统识别人脸" --glob "!tools/**" --glob "!data/**"

# 学号 / 学校邮箱痕迹
rg -n "学号|@.*\.edu(\.cn)?" --glob "!tools/**" --glob "!data/**" --glob "!CURSOR*.md"
```

## 本轮代码助手检查结果（2026-11-22）

| 项 | 结果 |
|---|---|
| git 仓库 | **尚未建仓**（`NO_GIT_REPO`）→ 建仓后须设匿名 user 并复查 `git log` |
| 「逐帧可控」作产品名 | 未作为产品名使用；仅出现在禁止说明中 |
| 「系统识别出镜」作正面宣称 | 未发现；出现处均为禁止/否定口径 |
| 学号 / `.edu` 邮箱 | 未发现业务文件写入；任务书/隐私说明中的禁止条文除外 |
| 人物代号 | 使用 `PersonA`…`PersonF` |

建仓与首次 push 前，队员须再跑上表命令并粘贴进 P10 终稿。
