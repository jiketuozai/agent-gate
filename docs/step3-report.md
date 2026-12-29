# Step 3 报告 · 源闸冒烟测试（临时 bare 仓库 15 场景，脱敏版）

- 日期：2026-12-22
- 执行环境：Windows + Git Bash（当时实测 `GNU bash 5.3.20` / `git 2.56.1.windows`）
- 被测对象：上游源闸 `ops/hooks/pre-receive-gate.sh`（基线 sha256 `c0c6ff1a156ae4cb7cd2cb9701696d3e42134534bbff5ba7133444b38761e7c5`，131,617 B）+ 源 `ops/hooks/policy/*` + 源 `OWNERS`（只读复制）
- 测试脚本：本包 `tools/smoke-gate.sh`（运行时自打印 `gate_sha256`、`gate_bytes`、bash 与 git 版本）
- 说明：下表为脱敏示意，身份与示例项目名已替换为通用占位符。本包 `tools/smoke-gate.sh` 的夹具也已同步改为通用占位身份与示例项目（属公开脱敏命名改写，与上游脚本非逐字节一致；运行时需先按你的仓库 policy 调整夹具）。

## 方法

1. `mktemp -d` 建临时目录；`git init --bare` 建 `origin.git`，`git init` 建最小种子仓：复制源 `OWNERS` + `ops/hooks/policy/*.txt` 与最小项目/台账骨架（项目 README/CHANGELOG、`20-projects/README.md`、`10-profile/conventions.md`、根 `CHANGELOG.md`、`60-bus/notes.md`、会话目录）。
2. 先无 hook 推送 `main` 完成 bootstrap，再把源闸副本安装为 `hooks/pre-receive`（对齐部署约束：先 bootstrap 再装 hook）。
3. 逐场景在临时 clone 里建分支/提交，带 `GITEA_PUSHER_NAME=<login>` 推送并断言退出码：
   - **应拒场景**另断言 stderr 命中闸的预期拒绝文案（防止「因别的错被拒」造成假通过）。
   - **应过场景**另断言远端 ref OID 等于本地新 commit OID（防止 commit 失败或 up-to-date 造成假通过）。
4. 脚本开启 `set -euo pipefail`，退出时由 `trap` 清理临时目录；全程不碰真仓与源闸。设置 `SMOKE_DUMP=1` 可打印每条 push 的原始输出供核对。

## 结果：PASS=15 FAIL=0

| # | 场景（脱敏示意） | 推送登录名（示意） | 期望 | 实际 | 命中原因摘要（应拒场景） |
|---|---|---|---|---|---|
| T01 | 身份 1 改自己有写权的项目 README | `git-<login-1>` | 过 | 过 | — |
| T02 | 身份 2 追加根 `CHANGELOG.md` 行（append-only 合法追加） | `git-<login-2>` | 过 | 过 | — |
| T03 | 普通写方改 `OWNERS`（rule 层） | `git-<login-1>` | 拒 | 拒 | 规则/人类层只许管理员：`OWNERS` |
| T04 | 普通写方改 `ops/hooks/policy/limits.txt`（rule 层） | `git-<login-1>` | 拒 | 拒 | 规则/人类层只许管理员：`limits.txt` |
| T05 | 普通写方改他人项目 README（越权 project 写） | `git-<login-1>` | 拒 | 拒 | 无权写该项目文件 |
| T06 | 改 `20-projects/README.md` 清单但 slug 未在 `projects.txt` 登记 | `git-<login-1>` | 拒 | 拒 | registry 清单行 slug 未登记 |
| T07 | 身份 3 写身份 1 的 `50-sessions/<id>/…`（self 层跨身份） | `git-<login-3>` | 拒 | 拒 | `OWNERS` 未覆盖该实例化路径（`{id}` 按推送身份代入 → fail-closed） |
| T08 | 新增含冲突标记的文件（内容 lint） | `git-<login-1>` | 拒 | 拒 | 含冲突标记 |
| T09 | 改写 `CHANGELOG.md` 旧行（append-only 禁改写） | `git-<login-3>` | 拒 | 拒 | append-only 区被改写 |
| T10 | 改 ledger 文件但缺 `Ledger-Provenance:` 尾注 | `git-<login-1>` | 拒 | 拒 | 缺 Ledger-Provenance 尾注 |
| T11 | 分支名 `feature/x`（不合法命名） | `git-<login-1>` | 拒 | 拒 | 非法分支名 |
| T12 | 未登记推送者（`GITEA_PUSHER_NAME` 不在 `actors.txt`） | 未知登录名 | 拒 | 拒 | 未登记推送者 |
| T13 | 普通写方直推 `main`（只允许合并器/管理员） | `git-<login-1>` | 拒 | 拒 | `main` 只许合并器/管理员 |
| T14 | 合并器合入合法任务线到 `main`（`--no-ff`） | `merge-login`（合并器登录名） | 过 | 过 | — |
| T15 | 管理员应急快进直推 `main` 改 `OWNERS` 注释行 | 管理员登录名 | 过 | 过 | — |

运行原始汇总行：`smoke-gate: PASS=15 FAIL=0`。

### 测试脚本编写经验记录（历史追记）

- T07 首轮期望原因写成「无权写…」，实际闸返回「OWNERS 未覆盖路径」，属于脚本断言文案对齐，非闸行为差异。
- 非阻断项清理：避免 `printf | grep -q` 在 `pipefail` 下的 SIGPIPE 风险，改为 here-string 输入；`head` 截断加 `|| true`；`trap` 先离开临时目录再删除。
- 部分拒绝文案的正则在末尾加 `$` 锚点后实测出现假失败，推测与 Windows 下输出行尾 `\r` 有关（未逐字节定论），最终只转义正则元字符、不加 `$` 锚点。

## 未覆盖（已知边界）

- 分支限额硬计数、force push、删任务分支与归档 ref（`refs/archive/*`）语义、tag 拒绝。
- 密钥扫描与 `secret-allowlist.txt` 豁免。
- 同批多 ref 推送、evil merge / 取侧回滚、坏 policy 入库拦截。
- 仅在 Git Bash 环境跑过，未在 Linux 容器内的 git 版本下复跑该脚本（派生闸另由 `smoke-generic.sh` 覆盖通用策略场景）。

## 怎么跑

在包含源 `OWNERS` 与源 `ops/` 的源仓库根（或向脚本传入源仓库根路径）执行参考脚本；内置夹具为通用占位身份/示例项目，需先按你的仓库 policy 调整：

```bash
bash tools/smoke-gate.sh [repo-root]
# 退出码：0 全过；1 有不符合项；2 环境/前置失败
```
