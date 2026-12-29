#!/usr/bin/env python3
"""replay.py — 历史提交对照回放（Step 2 验收口径）

对 origin/main 上最近 N 个非 merge 提交逐个跑 check.py（--commit，policy 取该提交父树），
因为「已进 main」= 当时过闸，check 结论应为 PASS；不一致的逐条列原因。

用法：
  python tools/replay.py --repo . --limit 30

退出码：0 = 全部一致；1 = 有不一致；2 = 读库错。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK = HERE / "check.py"
# 默认按通用占位身份映射提交作者 -> 推送登录名；其他身份可直接改此表或按仓库 identities.txt 调整
IDENTITIES = {f"agent-{i}": f"agent-{i}-login" for i in range(1, 7)}
IDENTITIES.update({"admin": "admin-login", "merge": "merge-login", "review": "review-login"})


def git(repo: str, *args: str) -> tuple[int, str]:
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    rc, log = git(a.repo, "log", "origin/main", "--no-merges",
                  f"-n{a.limit}", "--format=%H%x09%an%x09%ad%x09%s", "--date=short")
    if rc != 0:
        print(f"replay: git log 失败（rc={rc}）：读不到 origin/main？", file=sys.stderr)
        return 2
    rows = []
    for line in log.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        sha, author, date, subj = parts[0], parts[1], parts[2], "\t".join(parts[3:])
        actor = IDENTITIES.get(author)
        if not actor:
            rows.append((sha, author, date, subj, "SKIP", "作者不在默认身份映射表内，无 actor 可判"))
            continue
        p = subprocess.run([sys.executable, str(CHECK), "--repo", a.repo, "--commit", sha,
                            "--actor", actor], capture_output=True)
        out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        verdict = "PASS" if p.returncode == 0 else ("FAIL" if p.returncode == 1 else "ERR")
        fails = [l.strip() for l in out.splitlines() if l.startswith("[FAIL]")]
        rows.append((sha, author, date, subj, verdict, " / ".join(fails)[:400]))

    if not rows:
        print("replay: 采样为空（origin/main 上没有可判的提交）→ 退出码 2", file=sys.stderr)
        return 2

    ok = sum(1 for r in rows if r[4] == "PASS")
    fail = sum(1 for r in rows if r[4] == "FAIL")
    err = sum(1 for r in rows if r[4] == "ERR")
    skip = sum(1 for r in rows if r[4] == "SKIP")

    md = []
    md.append("# step2-report.md — 历史提交对照回放（Step 2）")
    md.append("")
    md.append("> 由 `tools/replay.py` 生成（只读回放，不改仓库）")
    md.append("")
    md.append(f"- 范围：`origin/main` 可达的最近 {a.limit} 个非 merge 提交（去掉 --first-parent，覆盖任务线作者）")
    md.append(f"- 结果：PASS {ok} / FAIL {fail} / ERR {err} / SKIP {skip}")
    md.append("- 判法：这些提交已进 main 说明当时过闸；check 判 FAIL 即对照不一致，逐条列原因")
    md.append("- 局限：v0.1 check 不覆盖 merge 树重算 / 分支全局限额 / 密钥扫描（见 spec.md §三）；负样本（被拒推送）留 Step 3 smoke tests")
    md.append("")
    md.append("| 提交 | 作者 | 日期 | check | 说明 |")
    md.append("|---|---|---|---|---|")
    for sha, author, date, subj, verdict, detail in rows:
        md.append(f"| `{sha[:8]}` | {author} | {date} | {verdict} | {detail or subj} |")
    text = "\n".join(md) + "\n"
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"replay: wrote {a.out}")
    print(f"replay: PASS={ok} FAIL={fail} ERR={err} SKIP={skip}")
    for r in rows:
        if r[4] == "FAIL":
            print(f"  FAIL {r[0][:8]} {r[1]} {r[5][:200]}")
    return 1 if (fail or err) else 0


if __name__ == "__main__":
    sys.exit(main())
