#!/usr/bin/env python3
"""check.py — 本地单机 check v0.2（影子模式）

定位：把 ops/hooks/pre-receive-gate.sh 的「可本地判定」判据抄成只读检查，
给写方在 push 之前自查 / 给路线 B 做历史对照回放。
**不接任何 hook、不改现役闸、不是服务端执法点**；现役闸仍是唯一执法。
注：merge 树重算用 `git merge-tree --write-tree`，会在对象库写入临时 tree 对象（不写 ref/不改工作区）。

用法（在仓库任意位置）：
  python tools/check.py \
      --repo /path/to/your/repo \
      --range <base>..<head> --actor agent-1-login [--branch agent/agent-1/foo] [--policy-ref <base>]

  # 单 commit（= 它的父..它）
  python check.py --repo . --commit <sha> --actor agent-1-login

判定范围（v0.2，对应 docs/spec.md）：
  - 分支命名（identity/<id>、agent/<id>/<slug>）
  - OWNERS 写权（最长前缀；rule/human/review/merge 拒；self/project 校验；ledger/registry 另验）
  - 内容 lint：冲突标记 / 单文件大小 / append-only 丢行
  - ledger：Ledger-Provenance 尾注 + 改动/删除行数（近似：git diff --numstat）
  - registry：projects.txt 只追加 + 五件套
  - merge 树重算（git merge-tree --write-tree）+ 取侧回滚（append-only 区 FAIL）
  - 密钥扫描（新增文件全文 / 改动文件新增行 / 提交说明；secret-allowlist 命中跳过）
  - policy 格式自检（仅 --branch main 且触及 policy/OWNERS 时对 head 树跑）
  - 提示（WARN，不参与 verdict）：分支限额本地计数、非快进
不覆盖（见 spec.md §三）：归档 ref 证据（本地无远端事件，只写边界）。

退出码：0 = 全部 PASS（允许 WARN）；1 = 有 FAIL；2 = 参数/读库错误。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def git(repo: str, *args: str, check: bool = True) -> tuple[int, str]:
    p = subprocess.run(
        ["git", "-C", repo, "-c", "core.quotepath=false", *args],
        capture_output=True,
    )
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} -> {p.returncode}: {err.strip()[:400]}")
    return p.returncode, out


def git_bytes(repo: str, *args: str) -> bytes:
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if p.returncode != 0:
        return b""
    return p.stdout


def glob_to_regex(pat: str) -> re.Pattern:
    out, i = [], 0
    while i < len(pat):
        c = pat[i]
        if c == "*":
            if pat[i : i + 2] == "**":
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(c))
        i += 1
    return re.compile("^" + "".join(out) + "$")


def literal_prefix_len(pat: str) -> int:
    idx = len(pat)
    for ch in "*?[":
        k = pat.find(ch)
        if k != -1:
            idx = min(idx, k)
    return idx


class Policy:
    def __init__(self, repo: str, ref: str):
        self.repo = repo
        self.ref = ref
        self.identities: dict[str, str] = {}     # login -> identity
        self.id_to_login: dict[str, str] = {}
        self.actors: dict[str, str] = {}         # login -> merge|review|admin
        for line in self._read("ops/hooks/policy/identities.txt").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            a = line.split()
            if len(a) >= 2:
                self.identities[a[1]] = a[0]
                self.id_to_login[a[0]] = a[1]
        for line in self._read("ops/hooks/policy/actors.txt").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            a = line.split()
            if len(a) >= 2:
                self.actors[a[1]] = a[0]
        self.limits: dict[str, str] = {}
        for line in self._read("ops/hooks/policy/limits.txt").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            self.limits[k.strip()] = v.strip()
        self.owners: list[tuple[str, str]] = []
        for line in self._read("OWNERS").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            a = line.split("\t")
            if len(a) >= 2:
                self.owners.append((a[0].strip(), a[1].strip()))
        self.append_only = [
            x.strip()
            for x in self._read("ops/hooks/policy/append-only.txt").splitlines()
            if x.strip() and not x.strip().startswith("#")
        ]
        # 2026-12-23 (v0.2)：密钥扫描排除清单（路径 glob TAB 理由）
        self.secret_allowlist: list[str] = []
        for line in self._read("ops/hooks/policy/secret-allowlist.txt").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            self.secret_allowlist.append(line.split("\t")[0].strip())
        self.projects: list[tuple[str, str]] = []
        for line in self._read("ops/hooks/policy/projects.txt").splitlines():
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            a = line.split("\t")
            if len(a) >= 2:
                self.projects.append((a[0].strip(), a[1].strip()))
        self.pre_commit_prefixes: set[str] | None = None

    def _read(self, path: str) -> str:
        p = subprocess.run(["git", "-C", self.repo, "show", f"{self.ref}:{path}"], capture_output=True)
        return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else ""

    def owner_role(self, path: str, ident: str) -> tuple[str | None, str | None, str]:
        """返回 (role, matched_pattern, note)。歧义/未覆盖返回 (None,...)"""
        hits: list[tuple[int, str, str]] = []
        for pat, role in self.owners:
            p = pat.replace("{id}", ident) if ident else pat
            if glob_to_regex(p).match(path):
                hits.append((literal_prefix_len(p), pat, role))
        if not hits:
            return None, None, "OWNERS 未覆盖（fail-closed）"
        best_len = max(h[0] for h in hits)
        best = [h for h in hits if h[0] == best_len]
        roles = {h[2] for h in best}
        if len(roles) > 1:
            return None, best[0][1], f"OWNERS 等长歧义：{sorted(roles)}"
        return best[0][2], best[0][1], ""

    def project_owner(self, path: str) -> str | None:
        best, bestlen = None, -1
        for prefix, owner in self.projects:
            p = prefix.rstrip("/")
            if path == p or path.startswith(p + "/"):
                if len(p) > bestlen:
                    best, bestlen = owner, len(p)
        return best


def decode(b: bytes) -> str:
    return b.decode("utf-8", "replace")


def list_changes(repo: str, parent: str | None, commit: str, merge_parents: list[str] | None = None):
    """返回 [(status, path, old_blob_exists)]；merge 只用 evil 文件（diff 与所有父都不同）。"""
    if merge_parents:
        # 简化：只取与非第一父比较仍有差异且与第一父也不同的路径（真正 evil）
        rc, out = git(repo, "diff-tree", "-r", "--no-renames", "--name-status", merge_parents[0], commit, check=False)
        res = []
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            st, path = parts[0][0], parts[1]
            if st == "D":
                continue  # 合并里删除不按 evil 处理（v0.1 边界）
            blob = git(repo, "rev-parse", f"{commit}:{path}", check=False)[1].strip()
            other = git(repo, "rev-parse", f"{merge_parents[1]}:{path}", check=False)[1].strip()
            if blob and other and blob == other:
                continue  # 与第二父一致 → 非 evil
            res.append((st, path, True))
        return res
    if parent:
        rc, out = git(repo, "diff-tree", "-r", "--no-renames", "--name-status", parent, commit, check=False)
    else:
        rc, out = git(repo, "diff-tree", "-r", "--no-renames", "--name-status", "--root",
                      "--no-commit-id", commit, check=False)
    res = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        res.append((parts[0][0], parts[1], parts[0][0] != "A"))
    return res


# ---- v0.2 新增：merge 树重算 / 取侧回滚 / 密钥扫描 / policy 自检 ----
SECRET_KEY_RE = re.compile(r"BEGIN (RSA |EC |OPENSSH |PGP |DSA )?PRIVATE KEY")
SECRET_TOK_RE = re.compile(
    r"\b(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|gho_[A-Za-z0-9]{36}|"
    r"github_pat_[A-Za-z0-9_]{22,}|xoxb-[0-9-]{10,}|xoxp-[0-9A-Za-z-]{10,}|"
    r"xoxa-[0-9A-Za-z-]{10,}|sk-[A-Za-z0-9]{20,}|sk-proj-[A-Za-z0-9_-]{20,}|"
    r"glpat-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35})")


def secret_scan_text(txt: str) -> str | None:
    """与现役闸 secret_scan 同特征；命中返回 '私钥'/'token'，否则 None。"""
    if SECRET_KEY_RE.search(txt):
        return "私钥"
    if SECRET_TOK_RE.search(txt):
        return "token"
    return None


def _allowlisted(path: str, pol: "Policy") -> bool:
    return any(glob_to_regex(a).match(path) for a in pol.secret_allowlist)


def _ls_tree_blobs(repo: str, ref: str) -> dict[str, str]:
    p = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "-z", ref], capture_output=True)
    res: dict[str, str] = {}
    if p.returncode != 0:
        return res
    for rec in p.stdout.decode("utf-8", "replace").split("\0"):
        if not rec or "\t" not in rec:
            continue
        meta, path = rec.split("\t", 1)
        parts = meta.split()
        if len(parts) >= 3:
            res[path] = parts[2]
    return res


def merge_tree_check(repo: str, commit: str, parents: list[str]) -> list[str]:
    """merge 树重算（闸 check_merge_main 口径）：恰好双父 → merge-tree --write-tree 与提交树逐字节比。"""
    if len(parents) != 2:
        return [f"merge 必须是恰好双父（当前 {len(parents)} 个父）"]
    old, tip = parents[0], parents[1]
    p = subprocess.run(["git", "-C", repo, "merge-tree", "--write-tree", old, tip], capture_output=True)
    if p.returncode != 0:
        why = (p.stderr.decode("utf-8", "replace").strip().splitlines() or [""])[0][:120]
        return [f"无法重算干净合并（rc={p.returncode}；冲突或 merge-tree 不可用 → fail-closed）{(' | ' + why) if why else ''}"]
    mt = p.stdout.decode("utf-8", "replace").splitlines()
    expect = next((l.strip() for l in mt if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", l.strip())), "")
    if not expect:
        return ["merge-tree 未返回树 OID（fail-closed）"]
    actual = git(repo, "rev-parse", f"{commit}^{{tree}}", check=False)[1].strip()
    if actual != expect:
        _, d = git(repo, "diff-tree", "-r", "--name-only", expect, actual, check=False)
        return ["merge 树与干净合并重算不一致（evil merge / 取侧回滚）| 差异文件：" + (" ".join(d.split()[:5]) or "<无法列出>")]
    return []


def take_side_paths(repo: str, commit: str, parents: list[str]) -> list[str]:
    """取侧回滚路径：结果 blob==第一父 且 另一父相对 merge-base 改过该路径（本地口径，无远端 refs）。"""
    if len(parents) < 2:
        return []
    p1 = parents[0]
    cblob = _ls_tree_blobs(repo, commit)
    p1blob = _ls_tree_blobs(repo, p1)
    out: list[str] = []
    for p in parents[1:]:
        rc, base = git(repo, "merge-base", p1, p, check=False)
        base = base.strip()
        if rc != 0 or not base:
            continue
        rc, d = git(repo, "diff", "--name-only", "--no-renames", base, p, check=False)
        if rc != 0:
            continue
        pblob = _ls_tree_blobs(repo, p)
        for f in [x for x in d.splitlines() if x]:
            if f in out:
                continue
            cb, b1, bp = cblob.get(f, "ABSENT"), p1blob.get(f, "ABSENT"), pblob.get(f, "ABSENT")
            if bp != b1 and cb == b1:
                out.append(f)
    return out


def validate_policy_ref(repo: str, ref: str) -> list[str]:
    """policy 格式自检（复刻现役闸 validate_policy_ref 的 6 组结构校验；返回错误串列表）。"""
    errs: list[str] = []
    policy = "ops/hooks/policy"
    for f in ("append-only.txt", "actors.txt", "identities.txt", "limits.txt", "projects.txt", "secret-allowlist.txt"):
        rc, out = git(repo, "ls-tree", ref, "--", f"{policy}/{f}", check=False)
        if rc != 0 or not out.strip():
            errs.append(f"{ref} 缺必需 policy 文件：{policy}/{f}（fail-closed）")
            continue
        if out.split()[0] not in ("100644", "100755"):
            errs.append(f"{ref} 的 policy 文件不是普通文件（mode 须 100644/100755，禁 symlink）：{policy}/{f}")

    def show(path: str) -> str:
        return git_bytes(repo, "show", f"{ref}:{path}").decode("utf-8", "replace").replace("\r", "")

    owners = show("OWNERS")
    if not owners.strip():
        errs.append(f"{ref}:OWNERS 缺失或为空（fail-closed：所有路径都会因未覆盖被拒）")
    for n, line in enumerate(owners.splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        if "\t" not in line:
            errs.append(f"{ref}:OWNERS 第 {n} 行不是 TAB 分隔（规则被静默忽略会放宽写权）：{line}")
            continue
        pat, perm = line.split("\t", 1)
        if not pat:
            errs.append(f"{ref}:OWNERS 第 {n} 行缺模式：{line}")
            continue
        if perm not in ("rule", "human", "self", "review", "merge", "project", "admin", "any", "ledger", "registry"):
            errs.append(f"{ref}:OWNERS 第 {n} 行写权非法（{perm}）：{line}")

    kv: dict[str, str] = {}
    for line in show(f"{policy}/limits.txt").splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            kv.setdefault(k.strip(), v.strip())
    ib = kv.get("identity_branches", "")
    if not ib:
        errs.append(f"{ref}:limits.txt 缺 identity_branches（身份集合为空 → 全部拒推）")
    ids: list[str] = []
    for one in [x for x in re.split(r"[,\s]+", ib) if x]:
        ids.append(one)
        if not re.fullmatch(r"[a-z0-9-]+", one):
            errs.append(f"{ref}:limits.txt 身份名非法（{one}）：只许 [a-z0-9-]")
    for f in ("max_task_branches_per_identity", "max_task_branches_total"):
        if not re.fullmatch(r"[0-9]+", kv.get(f, "") or ""):
            errs.append(f"{ref}:limits.txt 缺 {f} 或非整数（限额会静默失效，fail-closed）")

    for n, line in enumerate(show(f"{policy}/actors.txt").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        a = line.split()
        if len(a) != 2:
            errs.append(f"{ref}:actors.txt 第 {n} 行不是两列（<角色> <登录名>；该行会被静默忽略）：{line}")
            continue
        if a[0] not in ("merge", "review", "admin"):
            errs.append(f"{ref}:actors.txt 角色非法（{a[0]}，只许 merge/review/admin）：{line}")
    for n, line in enumerate(show(f"{policy}/identities.txt").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        a = line.split()
        if len(a) != 2:
            errs.append(f"{ref}:identities.txt 第 {n} 行不是两列（<身份> <登录名>；该行会被静默忽略）：{line}")
            continue
        if a[0] not in ids:
            errs.append(f"{ref}:identities.txt 身份未登记在 limits.txt identity_branches（{a[0]}）：{line}")

    seen: set[str] = set()
    for n, line in enumerate(show(f"{policy}/projects.txt").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "\t" not in line:
            errs.append(f"{ref}:projects.txt 第 {n} 行不是 TAB 分隔（该行 owner 会被静默忽略）：{line}")
            continue
        parts = line.split("\t")
        if len(parts) != 2:
            errs.append(f"{ref}:projects.txt 第 {n} 行有多个 TAB：{line}")
            continue
        pat, owner = parts
        if not pat:
            errs.append(f"{ref}:projects.txt 有空路径前缀：{line}")
            continue
        if not re.match(r"^20-projects/[a-z0-9][a-z0-9-]*$", pat):
            errs.append(f"{ref}:projects.txt 前缀不合规（应 20-projects/<slug>，slug=[a-z0-9][a-z0-9-]*）：{line}")
        # 【多 owner 2026-12-27】owner 列可为逗号分隔名单（逐项 ∈ identity_branches、无空项/空白/重复）
        members = owner.split(",")
        if (not owner or any((not m) or any(ch.isspace() for ch in m) for m in members)
                or len(set(members)) != len(members)):
            errs.append(f"{ref}:projects.txt owner 名单格式非法（逗号分隔、无空白/空项/重复）：{line}")
        elif ids:
            for m in members:
                if m not in ids:
                    errs.append(f"{ref}:projects.txt owner 不在 limits.txt identity_branches（{m}）：{line}")
        if pat in seen:
            errs.append(f"{ref}:projects.txt 前缀重复：{line}")
        seen.add(pat)
    return errs


def run(repo: str, base: str | None, head: str, actor: str, branch: str | None, policy_ref: str | None):
    findings: list[dict] = []
    policy_touched = False

    def add(level: str, rule: str, detail: str, commit: str = "", path: str = ""):
        findings.append({"level": level, "rule": rule, "detail": detail,
                         "commit": commit[:8], "path": path})

    pol = Policy(repo, policy_ref or base or head)
    role = pol.actors.get(actor) or pol.identities.get(actor) or None
    ident = pol.identities.get(actor)  # 身份名或 None（merge/review/admin）
    if not role:
        add("FAIL", "identity", f"未知 actor: {actor}（不在 actors.txt / identities.txt）")
        return findings

    # ---- 分支名 ----
    if branch and branch != "main" and not branch.startswith("refs/archive/"):
        if branch.startswith("identity/"):
            bid = branch.split("/", 1)[1]
            if bid != ident:
                add("FAIL", "branch", f"identity 分支 {branch} 与推送身份 {actor} 不符")
        elif branch.startswith("agent/"):
            parts = branch.split("/")
            if len(parts) != 3 or not SLUG_RE.match(parts[2]):
                add("FAIL", "branch", f"任务分支命名不合规（agent/<id>/<slug>）：{branch}")
            elif parts[1] != ident:
                add("FAIL", "branch", f"任务分支身份 {parts[1]} 与推送身份 {actor} 不符")
        else:
            add("FAIL", "branch", f"不允许的分支名：{branch}")
    elif not branch:
        add("WARN", "branch", "未给 --branch：跳过分支命名检查（自查时请补 --branch）")

    # ---- 枚举提交 ----
    if base:
        rc, out = git(repo, "rev-list", "--reverse", f"{base}..{head}", check=False)
        commits = [x.strip() for x in out.splitlines() if x.strip()]
    else:
        commits = [head]

    if not commits:
        add("WARN", "range", "base..head 没有提交")

    for c in commits:
        parents = git(repo, "rev-list", "--parents", "-n", "1", c)[1].split()[1:]
        # 预扫：本提交新增的 registry 行（新登记项目）先入内存 owner 表（闸同口径：新登记合 main 前可续推该目录）
        if parents and not _is_merge_sha(repo, c):
            _prescan_registry_additions(repo, pol, c, parents[0])
        msg = git(repo, "log", "-1", "--format=%B", c)[1]
        is_merge = len(parents) > 1
        changes = list_changes(repo, parents[0] if parents else None, c,
                               merge_parents=parents if is_merge else None)
        if is_merge:
            # v0.2：merge 树重算 + 取侧回滚（闸 check_merge_main / check_take_side_append_only 口径）
            for e in merge_tree_check(repo, c, parents):
                add("FAIL", "merge", e, c)
            ts = take_side_paths(repo, c, parents)
            have = {p for _, p, _ in changes}
            for f in ts:
                if any(glob_to_regex(a).match(f) for a in pol.append_only):
                    add("FAIL", "append-only", f"append-only 区被取侧回滚（merge 丢弃了另一父已过闸的新增行）：{f}", c, f)
                if f not in have:
                    changes.append(("M", f, True))
        ledger_files: list[str] = []
        for st, path, old_exists in changes:
            if path == "OWNERS" or path.startswith("ops/hooks/policy/"):
                policy_touched = True
            skip_write = False
            orole = pat = None
            if role == "admin":
                skip_write = True  # admin：gate 只做 policy 自检 + lint；v0.1 不判写权
            elif role in ("merge", "review"):
                add("WARN", "owners", f"{role} 角色在 v0.1 不判写权（见 spec §三）", c, path)
                skip_write = True
            else:
                orole, pat, note = pol.owner_role(path, ident or "")
                if orole is None:
                    add("FAIL", "owners", f"{path}：{note or '未覆盖'}", c, path)
                    skip_write = True  # 不 continue：lint/append-only 仍要查
            if not skip_write and orole is not None:
                ok = False
                if orole == "any":
                    ok = True
                elif orole == "self":
                    ok = ident is not None and f"/{ident}/" in f"/{path}"
                elif orole == "project":
                    _po = pol.project_owner(path) or ""
                    ok = bool(ident) and ident in _po.split(",")
                elif orole == "ledger":
                    ok = True  # 尾注与行数在本提交级另验
                    ledger_files.append(path)
                elif orole == "registry":
                    ok = True  # registry 另验
                elif orole in ("rule", "human", "review", "merge", "admin"):
                    ok = False
                    add("FAIL", "write", f"{path} 属 {orole} 层（{pat}），{ident or actor} 不可写", c, path)
                if not ok and orole in ("self", "project"):
                    add("FAIL", "write", f"{path} 写权不符（{orole} / {pat}），推送者 {ident or actor}", c, path)

            # ---- lint ----
            if st != "D":
                new_b = git_bytes(repo, "show", f"{c}:{path}")
                if b"\0" not in new_b[:8000]:
                    txt = decode(new_b)
                    if re.search(r"(?m)^(<<<<<<< |>>>>>>> )", txt):
                        add("FAIL", "lint", f"{path} 含冲突标记", c, path)
                maxsz = int(pol.limits.get("max_file_size_bytes", "5242880") or 5242880)
                if len(new_b) > maxsz:
                    add("FAIL", "lint", f"{path} {len(new_b)}B 超 max_file_size_bytes={maxsz}", c, path)

            # ---- append-only ----
            if old_exists and st in ("M", "D"):
                if any(glob_to_regex(a).match(path) for a in pol.append_only):
                    old_b = git_bytes(repo, "show", f"{parents[0]}:{path}")
                    new_b = git_bytes(repo, "show", f"{c}:{path}") if st != "D" else b""
                    if st == "D":
                        add("FAIL", "append-only", f"{path} 是只追加区，禁止删除文件", c, path)
                    else:
                        old_l = decode(old_b).replace("\r\n", "\n").split("\n")
                        new_l = decode(new_b).replace("\r\n", "\n").split("\n")
                        if new_l[: len(old_l)] != old_l:
                            add("FAIL", "append-only", f"{path} 只追加区旧行被改/删（旧行须为新内容前缀）", c, path)

            # ---- secret scan（v0.2：新增文件扫全文 / 改动文件扫新增行 / 命令与闸同口径）----
            if st != "D" and not _allowlisted(path, pol):
                if old_exists and parents:
                    rc, raw = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--unified=0",
                                  parents[0], c, "--", path, check=False)
                    if rc != 0:
                        add("FAIL", "secret", f"无法计算文件差异（fail-closed）：{path}", c, path)
                    else:
                        hunk, added = False, []
                        for line in raw.splitlines():
                            if line.startswith("@@"):
                                hunk = True
                            elif line.startswith("diff --git "):
                                hunk = False
                            elif hunk and line.startswith("+"):
                                added.append(line)
                        hit = secret_scan_text("\n".join(added)) if added else None
                        if hit:
                            add("FAIL", "secret", f"疑似{hit}：{path}", c, path)
                else:
                    hit = secret_scan_text(decode(git_bytes(repo, "show", f"{c}:{path}")))
                    if hit:
                        add("FAIL", "secret", f"疑似{hit}：{path}", c, path)

        # ---- ledger 提交级 ----
        if ledger_files and not is_merge:
            if not re.search(r"(?m)^Ledger-Provenance:[ \t]*\S", msg):
                add("FAIL", "ledger", "改 ledger 层但 commit message 缺 Ledger-Provenance 尾注", c)
            maxchg = int(pol.limits.get("ledger_max_changed_lines", "150") or 150)
            maxdel = int(pol.limits.get("ledger_max_deleted_lines", "40") or 40)
            if not parents:
                add("WARN", "ledger", "根提交无父：跳过 ledger 行数统计", c)
                ns = ""
            else:
                _, ns = git(repo, "diff", "--numstat", "--no-renames", parents[0],
                            c, "--", *ledger_files, check=False)
            add_n = del_n = 0
            for line in ns.splitlines():
                p = line.split("\t")
                if len(p) >= 3:
                    try:
                        add_n += int(p[0]) if p[0] != "-" else 0
                        del_n += int(p[1]) if p[1] != "-" else 0
                    except ValueError:
                        pass
            chg = add_n + del_n  # 近似：闸口径以 gate 为准
            if chg > maxchg or del_n > maxdel:
                add("FAIL", "ledger", f"ledger 行数超限（近似统计 changed={chg} > {maxchg} 或 deleted={del_n} > {maxdel}）", c)

        # ---- 提交说明密钥扫描（v0.2）----
        mh = secret_scan_text(msg) if msg else None
        if mh:
            add("FAIL", "secret", f"疑似{mh}：提交说明 {c[:8]}", c)

        # ---- registry 提交级 ----
        muted_reg = [p for _, p, _ in changes if p in ("ops/hooks/policy/projects.txt", "20-projects/README.md")]
        if muted_reg and not is_merge and role != "admin":
            _registry_check(repo, pol, c, parents, ident or "", changes, add)

    # ---- policy 格式自检（v0.2：仅 --branch main 且本轮触及 policy/OWNERS 时对 head 树跑）----
    if branch == "main" and policy_touched:
        for e in validate_policy_ref(repo, head):
            add("FAIL", "policy", e, head)

    # ---- 提示（v0.2：WARN，不参与 verdict；本地口径，远端以闸为准）----
    if branch and branch.startswith("agent/") and branch.count("/") == 2:
        myid = branch.split("/")[1]
        _, out = git(repo, "for-each-ref", "--format=%(refname)", "refs/heads/agent/", check=False)
        refs = [x.strip() for x in out.splitlines() if x.strip()]
        per = sum(1 for r in refs if r.startswith(f"refs/heads/agent/{myid}/"))
        try:
            lim_per = int(pol.limits.get("max_task_branches_per_identity", "0") or 0)
            lim_tot = int(pol.limits.get("max_task_branches_total", "0") or 0)
        except ValueError:
            lim_per = lim_tot = 0
        if (lim_per and per > lim_per) or (lim_tot and len(refs) > lim_tot):
            add("WARN", "limit", f"本地分支计数 per={per}/{lim_per} total={len(refs)}/{lim_tot}（本地口径，远端为准）")
    if base:
        rc, _ = git(repo, "merge-base", "--is-ancestor", base, head, check=False)
        if rc != 0:
            add("WARN", "force", "非快进（本地只提示；服务端闸硬拒）")

    return findings


def _is_merge_sha(repo: str, sha: str) -> bool:
    return len(git(repo, "rev-list", "--parents", "-n", "1", sha)[1].split()[1:]) > 1


def _prescan_registry_additions(repo: str, pol: "Policy", c: str, parent: str):
    pol.pre_commit_prefixes = {p for p, _ in pol.projects}  # 本提交前的 owner 表快照（防「同前缀重复」自证）
    old_pt = decode(git_bytes(repo, "show", f"{parent}:ops/hooks/policy/projects.txt"))
    new_pt = decode(git_bytes(repo, "show", f"{c}:ops/hooks/policy/projects.txt"))
    if not new_pt or new_pt == old_pt:
        return
    if old_pt and new_pt.startswith(old_pt):
        tail = new_pt[len(old_pt):]
        for line in tail.splitlines():
            parts = line.split("\t")
            if len(parts) == 2 and re.match(r"^20-projects/[a-z0-9][a-z0-9-]*$", parts[0]):
                if "," in parts[1]:
                    continue  # 多 owner 名单（2026-12-27）只能 admin 改；预扫不把非法追加行写进 owner 表
                if (parts[0], parts[1]) not in pol.projects:
                    pol.projects.append((parts[0], parts[1]))


def _registry_check(repo, pol: Policy, c: str, parents: list[str], ident: str, changes, add):
    parent = parents[0] if parents else None

    def show(ref: str | None, path: str) -> str:
        if ref is None:
            return ""
        return decode(git_bytes(repo, "show", f"{ref}:{path}"))

    # 20-projects/README.md：旧行须按序保留（只许加行；改/删/重排都拒）
    old_rm = show(parent, "20-projects/README.md").replace("\r\n", "\n")
    new_rm = show(c, "20-projects/README.md").replace("\r\n", "\n")
    if new_rm != old_rm and old_rm:
        old_nl = [l for l in old_rm.split("\n") if l.strip()]
        new_nl = [l for l in new_rm.split("\n") if l.strip()]
        it = iter(new_nl)
        if not all(any(nl == ol for nl in it) for ol in old_nl):
            add("FAIL", "registry", "20-projects/README.md 旧行被改/删/重排（只许加行）", c)

    # projects.txt：只许末尾追加（旧内容须为新内容前缀）、格式、owner、单提交上限
    old_pt = show(parent, "ops/hooks/policy/projects.txt")
    new_pt = show(c, "ops/hooks/policy/projects.txt")
    added = []
    if new_pt != old_pt:
        if not new_pt.startswith(old_pt):
            add("FAIL", "registry", "projects.txt 只许在文件末尾追加（旧行被改/删/重排）", c)
        else:
            added = [l for l in new_pt[len(old_pt):].splitlines() if l.strip()]
    if added:
        mx = int(pol.limits.get("registry_max_new_per_commit", "1") or 1)
        if len(added) > mx:
            add("FAIL", "registry", f"单提交新增登记 {len(added)} 行 > {mx}", c)
        known = pol.pre_commit_prefixes if pol.pre_commit_prefixes is not None else {p for p, _ in pol.projects}
        for l in added:
            parts = l.split("\t")
            if len(parts) != 2:
                add("FAIL", "registry", f"projects.txt 新增行不是 2 列 TAB 分隔：{l!r}", c)
                continue
            p, owner = parts[0], parts[1]
            m = re.match(r"^20-projects/([a-z0-9][a-z0-9-]*)$", p)
            if not m:
                add("FAIL", "registry", f"projects.txt 前缀不合规：{l!r}", c)
                continue
            slug = m.group(1)
            if "," in owner:
                add("FAIL", "registry", f"自助登记新项目只许单一 owner（多 owner 名单变更只能 admin 改）：{l!r}", c)
            elif owner != ident:
                add("FAIL", "registry", f"projects.txt 新行 owner={owner} 不是推送者 {ident}", c)
            if p in known:
                add("FAIL", "registry", f"projects.txt 前缀重复：{p}", c)
            # 五件套
            readme = show(c, f"20-projects/{slug}/README.md")
            if not re.search(rf"(\\\\[^\\/]+[\\/]ws[\\/]projects[\\/]|/workspace/projects[\\/]){re.escape(slug)}($|[\\/])",
                             readme.replace("\r\n", "\n"), re.M):
                add("FAIL", "registry", f"20-projects/{slug}/README.md 缺 workspace 指针行", c)
            chl = show(c, f"20-projects/{slug}/CHANGELOG.md")
            if not chl.strip():
                add("FAIL", "registry", f"20-projects/{slug}/CHANGELOG.md 缺失或空白", c)
            if not re.search(rf"(?m)^\| `{re.escape(slug)}/` \|", show(c, "20-projects/README.md").replace("\r\n", "\n")):
                add("FAIL", "registry", f"20-projects/README.md 清单缺 `{slug}/` 行", c)
            # 旧目录不得已存在
            if parent and git(repo, "cat-file", "-e", f"{parent}:20-projects/{slug}", check=False)[0] == 0:
                add("FAIL", "registry", f"20-projects/{slug} 在父提交已存在（旧项目不能自助登记）", c)
            # 清单行须本次新增
            if parent and re.search(rf"(?m)^\| `{re.escape(slug)}/` \|", show(parent, "20-projects/README.md").replace("\r\n", "\n")):
                add("FAIL", "registry", f"20-projects/README.md 父提交已有 `{slug}/` 行（须本次新增）", c)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--range", dest="rng")
    ap.add_argument("--commit")
    ap.add_argument("--actor", required=True)
    ap.add_argument("--branch")
    ap.add_argument("--policy-ref")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    base = head = None
    if a.rng:
        base, head = a.rng.split("..", 1)
        head = head or "HEAD"
        if not base:
            base = None
    elif a.commit:
        head = a.commit
        rc, out = git(a.repo, "rev-list", "--parents", "-n", "1", head, check=False)
        if rc != 0:
            print(f"check: 读不到 commit {head}", file=sys.stderr)
            return 2
        ps = out.split()[1:]
        base = ps[0] if ps else None
    else:
        print("check: 需要 --range 或 --commit", file=sys.stderr)
        return 2

    try:
        findings = run(a.repo, base, head, a.actor, a.branch, a.policy_ref)
    except RuntimeError as e:
        print(f"check: {e}", file=sys.stderr)
        return 2

    if a.json:
        print(json.dumps(findings, ensure_ascii=False, indent=2))
    else:
        fails = [f for f in findings if f["level"] == "FAIL"]
        warns = [f for f in findings if f["level"] == "WARN"]
        for f in findings:
            print(f"[{f['level']}] {f['rule']}: {f['detail']}")
        print(f"-- check verdict: {'FAIL' if fails else 'PASS'} (FAIL={len(fails)} WARN={len(warns)})")
    return 1 if any(f["level"] == "FAIL" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
