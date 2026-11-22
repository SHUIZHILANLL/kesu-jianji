#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
通过 GitHub REST API（Git Data API）把本仓库一次性推到远端，产生单个 commit。
适用场景：本机 git push（443）被重置，但 api.github.com 可达。

设计要点
- 令牌从系统凭据管理器读取（git credential fill），不落盘、不打印、不进命令行参数。
- 文件清单来自 `git ls-files`，自动遵守 .gitignore（data/、tools/、.env 天然不会进来）。
- blob 并发上传，tree 一次提交，最终只产生 1 个 commit，并附带标签。
- 默认拒绝覆盖远端已有历史，必须显式 --force。

用法
  python scripts/push_via_api.py --dry-run            # 只看会推什么
  python scripts/push_via_api.py                      # 建仓（如不存在）+ 推送 + 打标签
  python scripts/push_via_api.py --owner X --repo Y   # 指定仓库
"""

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

API = "https://api.github.com"
UA = "kesu-jianji-push/1.0"
# 匿名提交身份：必须显式写入 commit，否则 GitHub 会用 token 所属账号（真实姓名/邮箱）
AUTHOR = {
    "name": "TeamA-Dev",
    "email": "teama-dev@users.noreply.github.com",
}


# ---------- 令牌 ----------
def read_token_from_credential_manager():
    """向 git 凭据管理器索取 github.com 的令牌，不落盘。"""
    payload = "protocol=https\nhost=github.com\n\n"
    try:
        p = subprocess.run(
            ["git", "credential", "fill"],
            input=payload, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
    except FileNotFoundError:
        sys.exit("找不到 git 命令")
    if p.returncode != 0:
        sys.exit("git credential fill 失败：凭据管理器里可能没有 github.com 的登录信息")
    for line in p.stdout.splitlines():
        if line.startswith("password="):
            tok = line.split("=", 1)[1].strip()
            if tok:
                return tok
    sys.exit("凭据管理器里没有 github.com 的令牌")


# ---------- HTTP ----------
def api(method, path, token, body=None, retries=3, quiet=False):
    url = API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": UA,
    }
    last = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                raw = r.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as e:
            body_txt = e.read().decode("utf-8", "replace")
            if e.code in (422, 404, 409) or attempt == retries:
                if not quiet:
                    print(f"  ! {method} {path} -> {e.code}")
                raise RuntimeError(f"{method} {path} -> {e.code}\n{body_txt}") from None
            last = e
        except Exception as e:  # 网络抖动
            last = e
            if attempt == retries:
                raise
        time.sleep(1.5 * attempt)
    raise RuntimeError(str(last))


def try_get(path, token):
    try:
        return api("GET", path, token, quiet=True)
    except Exception:
        return None


# ---------- 本地文件 ----------
def list_tracked_files():
    p = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files", "-z"],
        capture_output=True, timeout=120,
    )
    if p.returncode != 0:
        sys.exit("git ls-files 失败")
    return [x for x in p.stdout.decode("utf-8").split("\0") if x]


def make_blob(token, rel_path):
    with open(rel_path, "rb") as f:
        content = f.read()
    b64 = base64.b64encode(content).decode("ascii")
    r = api("POST", f"/repos/{OWNER}/{REPO}/git/blobs", token,
            {"content": b64, "encoding": "base64"})
    return rel_path, r["sha"], len(content)


# ---------- 主流程 ----------
def main():
    global OWNER, REPO
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", default="SHUIZHILANLL")
    ap.add_argument("--repo", default="kesu-jianji")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--message", default=None)
    ap.add_argument("--tag", default="p9-ok")
    ap.add_argument("--force", action="store_true", help="允许覆盖远端已有历史")
    ap.add_argument("--orphan", action="store_true", help="新提交不带父提交：历史只保留一个匿名 commit")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    OWNER, REPO = args.owner, args.repo

    root = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                          capture_output=True, text=True).stdout.strip()
    if not root:
        sys.exit("不在 git 仓库内")
    os.chdir(root)

    files = list_tracked_files()
    total_bytes = sum(os.path.getsize(f) for f in files if os.path.exists(f))
    print(f"仓库：{OWNER}/{REPO}  分支：{args.branch}")
    print(f"待推送：{len(files)} 个文件，合计 {total_bytes/1024/1024:.2f} MB")

    big = [(f, os.path.getsize(f)) for f in files if os.path.exists(f) and os.path.getsize(f) > 40 * 1024 * 1024]
    if big:
        for f, s in big:
            print(f"  ! 超过 40MB（API 可能拒绝）：{f} {s/1024/1024:.1f} MB")

    if args.dry_run:
        for f in files[:15]:
            print("  -", f)
        if len(files) > 15:
            print(f"  ... 共 {len(files)} 个")
        return

    token = read_token_from_credential_manager()

    # 1. 仓库
    repo_info = try_get(f"/repos/{OWNER}/{REPO}", token)
    if repo_info is None:
        print("仓库不存在，创建私有仓库…")
        repo_info = api("POST", "/user/repos", token, {
            "name": REPO, "private": True, "auto_init": False,
            "description": "",
        })
    print(f"仓库就绪：{repo_info['full_name']}  private={repo_info.get('private')}")
    if not repo_info.get("private"):
        sys.exit("目标仓库是公开的，已中止。请先改为 Private。")

    # 2. 远端状态（空仓库需先初始化 Git 数据库，否则 blobs 会 409）
    parent_sha = None
    ref = try_get(f"/repos/{OWNER}/{REPO}/git/ref/heads/{args.branch}", token)
    if ref is None:
        print("仓库为空（Git 数据库未初始化），先建一个初始化提交…")
        api("PUT", f"/repos/{OWNER}/{REPO}/contents/.gitinit", token, {
            "message": "init empty repository",
            "content": base64.b64encode(b"init\n").decode("ascii"),
            "branch": args.branch,
        })
        ref = try_get(f"/repos/{OWNER}/{REPO}/git/ref/heads/{args.branch}", token)
        if ref is None:
            sys.exit("初始化后仍拿不到分支引用，已中止")
        print("  已初始化分支：", args.branch)
    elif not args.force:
        sys.exit(
            f"远端分支 {args.branch} 已存在（{ref['object']['sha'][:8]}）。\n"
            f"本次推送会用本地全量 tree 替换远端内容。确认无误请加 --force。"
        )
    if ref:
        parent_sha = ref["object"]["sha"]
        print(f"父提交：{parent_sha[:8]}")

    # 3. blob
    print(f"上传 blob（并发 {args.workers}）…")
    tree_items, done = [], 0
    mode_map = {}
    ls = subprocess.run(["git", "ls-files", "-s", "-z"], capture_output=True)
    for rec in ls.stdout.decode("utf-8").split("\0"):
        if not rec.strip():
            continue
        meta, path = rec.split("\t", 1)
        mode_map[path] = meta.split()[0]

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(make_blob, token, f): f for f in files if os.path.exists(f)}
        for fut in as_completed(futs):
            path, sha, size = fut.result()
            mode = mode_map.get(path, "100644")
            tree_items.append({"path": path, "mode": mode, "type": "blob", "sha": sha})
            done += 1
            if done % 20 == 0 or done == len(futs):
                print(f"  {done}/{len(futs)}")

    # 4. tree
    print("创建 tree…")
    tree = api("POST", f"/repos/{OWNER}/{REPO}/git/trees", token, {"tree": tree_items})
    tree_sha = tree["sha"]
    print("  tree:", tree_sha[:8], "条目数:", len(tree_items))

    # 5. commit
    msg = args.message or (
        "import: P0-P10 artifacts (dev 2026-11-17..2026-11-22); "
        "pushed via Git Data API (git push blocked by network), single squashed commit"
    )
    print("创建 commit…")
    parents = [] if args.orphan else ([parent_sha] if parent_sha else [])
    commit = api("POST", f"/repos/{OWNER}/{REPO}/git/commits", token, {
        "message": msg, "tree": tree_sha, "parents": parents,
        "author": AUTHOR, "committer": AUTHOR,
    })
    commit_sha = commit["sha"]
    print("  commit:", commit_sha[:8])

    # 6. ref
    if ref:
        api("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/{args.branch}", token, {
            "sha": commit_sha, "force": True,
        })
    else:
        api("POST", f"/repos/{OWNER}/{REPO}/git/refs", token, {
            "ref": f"refs/heads/{args.branch}", "sha": commit_sha,
        })
    print(f"分支 {args.branch} 已更新")

    # 7. 本地记录 origin（便于以后 git fetch；不写入任何令牌）
    subprocess.run(["git", "remote", "remove", "origin"], capture_output=True)
    subprocess.run(["git", "remote", "add", "origin",
                    f"https://github.com/{OWNER}/{REPO}.git"], capture_output=True)

    # 8. 标签
    if args.tag:
        print(f"创建标签 {args.tag}…")
        tag_obj = api("POST", f"/repos/{OWNER}/{REPO}/git/tags", token, {
            "tag": args.tag, "message": args.tag, "object": commit_sha, "type": "commit",
        })
        try:
            api("POST", f"/repos/{OWNER}/{REPO}/git/refs", token, {
                "ref": f"refs/tags/{args.tag}", "sha": tag_obj["sha"],
            })
            print("  标签已推送")
        except RuntimeError as e:
            print("  标签已存在，删除后重建…")
            api("DELETE", f"/repos/{OWNER}/{REPO}/git/refs/tags/{args.tag}", token)
            tag_obj = api("POST", f"/repos/{OWNER}/{REPO}/git/tags", token, {
                "tag": args.tag, "message": args.tag, "object": commit_sha, "type": "commit",
            })
            api("POST", f"/repos/{OWNER}/{REPO}/git/refs", token, {
                "ref": f"refs/tags/{args.tag}", "sha": tag_obj["sha"],
            })
            print("  标签已重建")

    print("\n完成。")
    print(f"  https://github.com/{OWNER}/{REPO}")
    print(f"  commit {commit_sha}")
    print(f"  文件数 {len(tree_items)}，字节 {total_bytes}")
    print("\n提示：本次为 squash 导入，只有一个 commit。")
    print("     日常提交仍建议修好 git 通道（见 README 或询问），API 每次全量提交不划算。")


if __name__ == "__main__":
    main()
