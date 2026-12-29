#!/usr/bin/env bash
# smoke-gate.sh — Step 3 冒烟测试（参考用）：临时 bare 仓库 + 源闸副本，跑「应过 / 应拒」场景。
# 只读复制源闸与 policy，不动源闸/真仓；场景全部发生在 mktemp 临时目录里。
# 每个「应拒」场景除判 rc≠0 外，还断言 stderr 命中预期拒绝原因（防「因别的错被拒」假通过）。
# 注意：本脚本为参考用夹具，内置通用占位身份/登录名（agent-1..3 / agent-N-login、merge-login、admin-login）
# 与示例项目（20-projects/example 归 agent-1、20-projects/other 归他人）。请按你自己仓库的
# identities.txt / actors.txt / projects.txt / OWNERS 调整下方夹具后再运行。
# 用法（Git Bash / Linux 均可）：
#   bash tools/smoke-gate.sh [repo-root]
# 退出码：0 全过；1 有不符合项；2 环境/前置失败。
set -euo pipefail
SRC="${1:-$(cd "$(dirname "$0")/../../.." && pwd)}"
SRC="$(cd "$SRC" 2>/dev/null && pwd)" || { echo "FAIL: 无效仓库根：${1:-}" >&2; exit 2; }
GATE="$SRC/ops/hooks/pre-receive-gate.sh"
[ -f "$GATE" ] || { echo "FAIL: 找不到闸 $GATE" >&2; exit 2; }
for f in OWNERS ops/hooks/policy/actors.txt ops/hooks/policy/identities.txt \
         ops/hooks/policy/limits.txt ops/hooks/policy/projects.txt \
         ops/hooks/policy/append-only.txt ops/hooks/policy/secret-allowlist.txt; do
    [ -f "$SRC/$f" ] || { echo "FAIL: 缺种子文件 $SRC/$f" >&2; exit 2; }
done
WORK="$(mktemp -d 2>/dev/null)" || { echo "FAIL: mktemp" >&2; exit 2; }
trap 'cd "$WORK" 2>/dev/null || true; rm -rf "$WORK" 2>/dev/null || true' EXIT

# 运行环境与闸指纹（可复现证据）
if command -v sha256sum >/dev/null 2>&1; then GATE_SHA="$(sha256sum "$GATE" | awk '{print $1}')"
else GATE_SHA="$(shasum -a 256 "$GATE" | awk '{print $1}')"; fi
printf 'smoke-gate: gate_sha256=%s gate_bytes=%s\n' "$GATE_SHA" "$(wc -c < "$GATE" | tr -d ' ')"
printf 'smoke-gate: %s / %s\n' "$(bash --version | head -1)" "$(git --version)"

BARE="$WORK/origin.git"
SEED="$WORK/seed"
git init --bare -q "$BARE" || exit 2
git init -q -b main "$SEED" || exit 2

(
  cd "$SEED" || exit 1
  git config user.name smoke; git config user.email smoke@local; git config core.autocrlf false
  cp "$SRC/OWNERS" OWNERS
  mkdir -p ops/hooks/policy 20-projects/example 20-projects/other 10-profile 60-bus 50-sessions/agent-1
  cp "$SRC"/ops/hooks/policy/*.txt ops/hooks/policy/
  printf '# example\n\nworkspace: \\\\fileserver\\ws\\projects\\example\n' > 20-projects/example/README.md
  printf '# example chg\n' > 20-projects/example/CHANGELOG.md
  printf '# other\n\nworkspace: \\\\fileserver\\ws\\projects\\other\n' > 20-projects/other/README.md
  printf '# other chg\n' > 20-projects/other/CHANGELOG.md
  printf '# projects\n\n| `example/` | agent-1 |\n| `other/` | agent-2 |\n' > 20-projects/README.md
  printf '# conventions\n\n- old line\n' > 10-profile/conventions.md
  printf '# CHANGELOG\n\n- old line\n' > CHANGELOG.md
  printf '# bus\n' > 60-bus/notes.md
  printf '# session\n' > 50-sessions/agent-1/2026-12-22-seed.md
  git add -A && git commit -qm 'seed: minimal policy seed'
  git push -q "$BARE" main:refs/heads/main
) || { echo "FAIL: 种子推送失败" >&2; exit 2; }

# 装闸（bootstrap 完成之后再装，与部署约束一致）
cp "$GATE" "$BARE/hooks/pre-receive" && chmod +x "$BARE/hooks/pre-receive" || exit 2

WT="$WORK/wt"
git clone -q "$BARE" "$WT" || exit 2
cd "$WT" || exit 2
git config user.name smoke; git config user.email smoke@local; git config core.autocrlf false

PASS=0; FAIL=0; FAILED=""
RC=0; OUT=""
push_as() { # $1=actor $2=refspec
  set +e
  OUT="$(GITEA_PUSHER_NAME="$1" git push -q origin "$2" 2>&1)"; RC=$?
  set -e
}
reset_to_main() {
  git checkout -q -B _smoke origin/main && git reset -q --hard origin/main && git clean -qfd
}
case_push() { # $1=label $2=actor $3=localbranch $4=remoteref $5=want(accept|reject) [$6=reason ERE]
  push_as "$2" "$3:$4"
  local got; if [ "$RC" -eq 0 ]; then got=accept; else got=reject; fi
  if [ "${SMOKE_DUMP:-}" = 1 ]; then { printf '  [dump %s] %s\n' "$1" "$(printf '%s' "$OUT" | tr '\n' ' ' | cut -c1-300)" >&2 || true; }; fi
  local why_ok=1
  if [ "$got" = reject ] && [ "${6:-}" != "" ]; then
    grep -qE "$6" <<< "$OUT" || why_ok=0
  fi
  if [ "$got" = "$5" ] && [ "$why_ok" = 1 ]; then
    # accept 场景加验：远端 ref 必须真的指向本地这个新 commit（防 commit 失败/Everything up-to-date 假过）
    if [ "$got" = accept ]; then
      local remote_sha local_sha
      remote_sha="$(git ls-remote origin "$4" | awk '{print $1}')"
      local_sha="$(git rev-parse "$3")"
      if [ -z "$remote_sha" ] || [ "$remote_sha" != "$local_sha" ]; then
        FAIL=$((FAIL+1)); FAILED="$FAILED$1(远端 oid 未更新); "
        printf 'FAIL %-46s accept 但远端 oid 未更新（remote=%s local=%s）\n' "$1" "${remote_sha:0:8}" "${local_sha:0:8}"
        return 0
      fi
    fi
    PASS=$((PASS+1)); printf 'ok   %-46s want=%-6s got=%-6s\n' "$1" "$5" "$got"
  else
    FAIL=$((FAIL+1)); FAILED="$FAILED$1; "
    if [ "$got" != "$5" ]; then
      printf 'FAIL %-46s want=%-6s got=%-6s\n' "$1" "$5" "$got"
    else
      printf 'FAIL %-46s got=reject 但原因不含 /%s/\n' "$1" "${6:-}"
    fi
    printf '%s\n' "$OUT" | sed 's/^/     | /' | head -10 || true
  fi
}

# ---- 应过 ----
reset_to_main
git checkout -q -b agent/agent-1/smoke-ok
printf 'x\n' >> 20-projects/example/README.md
git commit -qam 'smoke: agent-1 edits own project'
case_push 'T01 agent-1 改自己项目' agent-1-login agent/agent-1/smoke-ok refs/heads/agent/agent-1/smoke-ok accept

reset_to_main
git checkout -q -b agent/agent-2/smoke-append
printf -- '- appended line\n' >> CHANGELOG.md
git commit -qam 'smoke: agent-2 appends changelog'
case_push 'T02 agent-2 追加 CHANGELOG(append-only)' agent-2-login agent/agent-2/smoke-append refs/heads/agent/agent-2/smoke-append accept

# ---- 应拒 ----
reset_to_main; git checkout -q -b agent/agent-1/smoke-own
printf '# hack\n' >> OWNERS; git commit -qam 'smoke: agent-1 edits OWNERS'
case_push 'T03 agent-1 改 OWNERS(rule)' agent-1-login agent/agent-1/smoke-own refs/heads/agent/agent-1/smoke-own reject '规则/人类层只许管理员：OWNERS'

reset_to_main; git checkout -q -b agent/agent-1/smoke-pol
printf 'max_file_size_bytes=999999999\n' >> ops/hooks/policy/limits.txt; git commit -qam 'smoke: agent-1 edits policy'
case_push 'T04 agent-1 改 policy/limits.txt(rule)' agent-1-login agent/agent-1/smoke-pol refs/heads/agent/agent-1/smoke-pol reject '规则/人类层只许管理员：ops/hooks/policy/limits\.txt'

reset_to_main; git checkout -q -b agent/agent-1/smoke-other
printf 'x\n' >> 20-projects/other/README.md; git commit -qam 'smoke: agent-1 edits other'
case_push 'T05 agent-1 改别人项目 other(project)' agent-1-login agent/agent-1/smoke-other refs/heads/agent/agent-1/smoke-other reject '无权写项目文件 20-projects/other/README\.md'

reset_to_main; git checkout -q -b agent/agent-1/smoke-reg
printf '| `zzz/` | X |\n' >> 20-projects/README.md; git commit -qam 'smoke: agent-1 edits registry readme'
case_push 'T06 agent-1 改 20-projects/README.md(registry 未登记 slug)' agent-1-login agent/agent-1/smoke-reg refs/heads/agent/agent-1/smoke-reg reject 'registry：20-projects/README\.md 新增清单行的 slug 未在 projects\.txt 登记（zzz）'

reset_to_main; git checkout -q -b agent/agent-3/smoke-self
printf 'x\n' > 50-sessions/agent-1/2026-12-22-x.md; git add -A; git commit -qm 'smoke: agent-3 writes agent-1 session'
case_push 'T07 agent-3 写 agent-1 会话目录(self)' agent-3-login agent/agent-3/smoke-self refs/heads/agent/agent-3/smoke-self reject 'OWNERS 未覆盖路径：50-sessions/agent-1'

reset_to_main; git checkout -q -b agent/agent-1/smoke-conf
printf '<<<<<<< HEAD\na\n>>>>>>> b\n' > 20-projects/example/conflict.md; git add -A; git commit -qm 'smoke: conflict marker'
case_push 'T08 冲突标记(lint)' agent-1-login agent/agent-1/smoke-conf refs/heads/agent/agent-1/smoke-conf reject '含冲突标记'

reset_to_main; git checkout -q -b agent/agent-3/smoke-ao
printf '# CHANGELOG\n\n- changed old line\n' > CHANGELOG.md; git commit -qam 'smoke: rewrite append-only line'
case_push 'T09 改 append-only 旧行' agent-3-login agent/agent-3/smoke-ao refs/heads/agent/agent-3/smoke-ao reject 'append-only 区被改写'

reset_to_main; git checkout -q -b agent/agent-1/smoke-ledger
printf -- '- new ledger line\n' >> 10-profile/conventions.md; git commit -qam 'smoke: ledger edit without provenance'
case_push 'T10 ledger 缺 Ledger-Provenance 尾注' agent-1-login agent/agent-1/smoke-ledger refs/heads/agent/agent-1/smoke-ledger reject '缺 Ledger-Provenance 尾注'

reset_to_main; git checkout -q -b feature/x
printf 'y\n' >> 60-bus/notes.md; git commit -qam 'smoke: bad branch'
case_push 'T11 分支命名不合法 feature/x' agent-1-login feature/x refs/heads/feature/x reject '非法分支名：'

reset_to_main; git checkout -q -b agent/agent-1/smoke-unk
printf 'y\n' >> 60-bus/notes.md; git commit -qam 'smoke: unknown actor'
case_push 'T12 未登记推送者' git-nobody agent/agent-1/smoke-unk refs/heads/agent/agent-1/smoke-unk reject '未登记推送者'

reset_to_main; git checkout -q -b _direct
printf 'y\n' >> 60-bus/notes.md; git commit -qam 'smoke: agent-1 direct main'
case_push 'T13 agent-1 直推 main(只许 merge/admin)' agent-1-login _direct refs/heads/main reject 'main 只许合并器/管理员'

# T14 合并器合入一条合法任务线到 main（应过）
git fetch -q origin
git checkout -q -B _merge origin/main && git merge -q --no-ff --no-edit origin/agent/agent-1/smoke-ok -m 'merge: smoke-ok -> main'
case_push 'T14 merge-login 合入任务线到 main' merge-login _merge refs/heads/main accept

# T15 admin 应急直推 main 改规则层（应过；仅快进）
git fetch -q origin
git checkout -q -B _admin origin/main
printf '\n# smoke-admin-comment\n' >> OWNERS
git commit -qam 'smoke: admin rule edit'
case_push 'T15 admin-login 应急直推 main(快进)' admin-login _admin refs/heads/main accept

echo '----'
echo "smoke-gate: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ] || { echo "未过：$FAILED"; exit 1; }
exit 0
