# 协作与日常操作手册（WORKFLOW）

> 面向本队 4 人。**只有 B 提交代码**，其他人只收文件、不提需求给 Cursor。
> 环境：Windows + PowerShell。所有命令都在仓库根目录执行（`C:\Users\UFO\Desktop\yinxiang`）。

---

## 0. 第一次上手（只做一次）

```powershell
cd C:\Users\UFO\Desktop\yinxiang

# 1. 安装（含开发依赖）
python -m pip install -e ".[dev]"

# 2. 首次需要生成中文语音夹具时才装
python -m pip install -e ".[fixtures]"

# 3. 生成可复现夹具（8 段，含中文语音）
python scripts/make_fixtures.py

# 4. 跑测试：应全绿
pytest -q

# 5. 起 Web 服务，浏览器打开 http://127.0.0.1:8000/
python -m src.api --host 127.0.0.1 --port 8000
```

Android（可选，需要 Android SDK 与模拟器）：

```powershell
cd android
.\gradlew.bat :app:installDebug
# 模拟器里访问电脑上的服务用 http://10.0.2.2:8000/
```

> FFmpeg 解析顺序：`tools/ffmpeg/`（便携版）→ 系统 PATH。**便携版不入库**，换机器要自己放回 `tools/ffmpeg/`。

---

## 1. 每天的五步循环

```powershell
cd C:\Users\UFO\Desktop\yinxiang

git status                                      # ① 看现在改了什么

# ……写代码 / 让 Cursor 改……（一次只做一个阶段）

pytest -q                                       # ② 测试全绿
powershell -File scripts\check_repo_anon.ps1    # ③ 匿名自检，退出码 0 才继续

git add -A
git commit -m "feat(web): 时间线页加 why 徽标"    # ④ 一次改动一个 commit
git push origin main                            # ⑤ 推上去
```

**顺序不能省**：测试红着就提交，会让回滚点变脏；不自检就推送，可能把真名/素材推上去。

---

## 2. commit message 约定

| 前缀 | 用于 | 例 |
|---|---|---|
| `feat(模块):` | 新功能 | `feat(web): 时间线页加 why 徽标` |
| `fix(模块):` | 修 bug | `fix(render): 局部重渲漏算帧数` |
| `docs:` | 文档 | `docs: 补充复用边界表` |
| `test:` | 测试 | `test(p5): 补删人用例` |
| `chore:` | 杂项/脚本 | `chore: 加推前自检脚本` |

> `git log` 就是"开发过程"的证据，比赛评分里有软件过程分。**别攒一周一次提交**。

---

## 3. 改坏了怎么回退

```powershell
git log --oneline                     # 看历史，挑一个哈希
git checkout p9-ok -- .               # 回到 P9 全绿状态，丢弃工作区改动
git reset --hard p9-ok                # 彻底回到那个状态（当前未提交改动全丢）
git revert <哈希>                     # 撤销某次提交（安全，会生成新 commit，可推送）
git stash                             # 临时收起当前改动，改完再 git stash pop
```

**推荐**：想撤销已推送的提交用 `git revert`；只是想回到干净状态用 `checkout`。
**别用** `git reset --hard` 之后又 `--force` 推送，除非你明确要覆盖远端历史。

---

## 4. 让 Cursor 干活（每次只说这一句）

> 读根目录《CURSOR实现任务书-可溯剪辑-分阶段可验证.md》和 `docs/phase-reports/` 里最近一份报告，只做 **PXX**，做完按模板写 `docs/phase-reports/PXX.md`，跑该阶段的验收命令，通过再告诉我。

三条纪律：

1. **一次只做一个阶段**。它顺手写了下一阶段的东西，就 `git checkout -- .` 撤掉。
2. **它说"完成"不等于完成**，你要自己跑一遍验收命令，把输出贴进报告。
3. **不要让它读整份任务书**，只给它当前阶段那一段 + 相关两三个文件路径。

---

## 5. 团队分工（谁能碰仓库）

| 人 | 职责 | 是否提交代码 |
|---|---|---|
| **B** | 管 Cursor、跑验收、写阶段报告、推仓库 | **是，唯一** |
| A | 写计划书、答辩主讲；技术方案先和 B 对过 | 否 |
| C | 界面与演示视频；改 UI 时把 HTML/CSS 片段交给 B 合入 | 否 |
| D | 问卷、访谈、竞品对比、匿名自检、素材与授权 | 否 |

**不给队员加 GitHub 协作者**——协作者列表会显示真实账号名，等于在仓库里留身份痕迹。要文件就单独发。

---

## 6. 每周日要看的三样东西

1. `docs/phase-reports/STATUS.md` —— 阶段看板，有没有红灯卡住
2. `git log --oneline -10` —— 这周做了什么
3. `powershell -File scripts\check_repo_anon.ps1` —— 仓库是否仍然干净

阶段通过后，**顺手更新 STATUS.md 的那一行**（状态、日期、commit 哈希），这是软件过程分的直接证据。

---

## 7. 速查表

| 我想…… | 命令 |
|---|---|
| 看仓库有没有问题 | `powershell -File scripts\check_repo_anon.ps1` |
| 看改了哪些文件 | `git status` |
| 看历史 | `git log --oneline` |
| 提交并推送 | `git add -A; git commit -m "..."; git push origin main` |
| 回滚到全绿 | `git reset --hard p9-ok` |
| 临时收起改动 | `git stash` / `git stash pop` |
| 看谁提交过 | `git log --format='%an <%ae>' \| Sort-Object -Unique` |
| 网络抽风推不上 | `python scripts\push_via_api.py --force` |
| 起服务 | `python -m src.api --host 127.0.0.1 --port 8000` |
| 跑测试 | `pytest -q` |
| 重新生成夹具 | `python scripts/make_fixtures.py` |

---

## 8. 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| `git push` 报 `Connection reset` | 网络间歇性重置 443 | 重试；仍不行用 `python scripts\push_via_api.py --force`（Git Data API，会 squash 成单个 commit） |
| `POST /git/blobs -> 409 Git Repository is empty` | 空仓库未初始化 Git 数据库 | 脚本已自动处理（先建一个初始化提交） |
| 远端 commit 作者是真名/QQ 邮箱 | API 建 commit 默认用 token 所属账号 | 脚本已显式写入 `AUTHOR`；检查 `git log --format='%an <%ae>'` |
| `Test-Path : Illegal characters in path` | `git ls-files` 对中文名输出八进制转义 | 用 `git -c core.quotepath=false ls-files`；仓库已设 `core.quotepath false` |
| PowerShell 跑 `.ps1` 中文乱码 | PS 5.1 按 GBK 读 UTF-8 无 BOM | 脚本必须存为 **UTF-8 with BOM** |
| `pytest` 报找不到 ffmpeg | 只认 `tools/ffmpeg/` 与 PATH | 把便携版放回 `tools/ffmpeg/`，或装系统 FFmpeg 并加入 PATH |
| 端口 8000 被占用 | 上次服务没关 | `Get-NetTCPConnection -LocalPort 8000` 找到 PID 后 `Stop-Process -Id <PID>` |
| Android 连不上服务 | 明文 HTTP 被拦 / 地址写错 | 模拟器用 `10.0.2.2`，真机用局域网 IP；manifest 已开 cleartext |

---

## 9. 红线（任何时候都不能做）

1. 不把 `data/`、`tools/`、`.env`、真实人脸素材提交进仓库（`.gitignore` 已挡，别用 `git add -f` 绕过）。
2. 不在仓库、注释、界面、文件名里出现真实校名、姓名、学号、实验室名；人物一律 `PersonA`…`PersonF`。
3. 不把令牌写进任何文件或 commit（令牌只在凭据管理器里）。
4. 不整仓 fork 别人的剪辑项目；引用思路可以，代码自己写。
5. 不把未实测的耗时写成承诺（"12 秒出片"这类表述，任务书已明确禁止）。
6. 口径只说：**贡献者覆盖由系统计算；出镜者由人工标注。** 不说"系统能识别人"。
