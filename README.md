# 通用 Git 推闸治理规则层（open-core 引擎层）

一套基于 Git 服务端 `pre-receive` 钩子与 `OWNERS` 最长前缀匹配写权矩阵的 **fail-closed** 协作治理层，附带规则派生生成器、push 前单机影子检查（`check`）、历史提交回放与端到端冒烟脚本。

本目录是上游治理仓库 **open-core 开源引擎层**的干净暂存树：只包含规则层、执行层钩子的脱环境派生副本、5 个配套脚本与脱敏文档。

## 边界：包含什么、不包含什么

**包含（本目录内容）：**
- `rules/`：预生成的通用规则派生包，共 10 个文件（`OWNERS`、`README.md`、`manifest.json`、`ops/hooks/pre-receive-gate.sh` 脱环境补丁副本、`ops/hooks/policy/` 下 6 个策略文件）。
- `tools/`：5 个配套脚本（`check.py`、`replay.py`、`gen_rules.py`、`smoke-gate.sh`、`smoke-generic.sh`）与 1 个单元测试文件（`test_check_v02.py`，7 个用例）。
- `docs/`：脱敏后的判据规格、基线与各阶段验证报告（目前仅中文）。

**不包含（不在开源范围）：**
- Gitea 服务端部署、合并器守护进程、HTTP 消息总线、状态看板、审方调度与定时任务。
- 私有项目数据、会话台账、席位拓扑、真实账号与任何 token / 凭据。
- 上游真实（未脱环境）的 `ops/` 源目录；`rules/` 是由上游源派生的通用版本，不是手抄副本。

## 重要原则

1. **唯一执法点在服务端**：`pre-receive` 钩子是唯一硬执法点。`tools/check.py` 只是本地只读影子自查，不会取代服务端钩子。
2. **fail-closed**：`OWNERS` 未覆盖的路径一律拒绝；策略文件缺失或格式错误一律拒绝；派生生成器自检命中残留原始标识即退出且不写盘。
3. **身份与写权**：推送者身份由服务端注入（如 Gitea 的 `GITEA_PUSHER_NAME`）映射到 `identities.txt` / `actors.txt`；写权按 `OWNERS` 最长前缀匹配，层别含 `rule`、`human`、`self`、`review`、`merge`、`any`、`ledger`、`project`、`registry`。
4. **脱环境派生闸的唯一判据差异**：派生版 `pre-receive-gate.sh` 把项目 `workspace:` 指针校验从固定内网地址放宽为任意 `<host>`（`\\<host>\ws\projects\<slug>` 或 `/workspace/projects/<slug>`）。除此之外的写权、append-only、ledger、registry、合并保护等判据逻辑保持一致（详见 `docs/spec.md` 与 `docs/step5-report.md`）。
5. **上报默认关闭**：派生闸的总线上报地址由环境变量 `GATE_AB_URL` 控制，默认为空；为空时钩子不发任何 HTTP 请求。其余可配环境变量：`GATE_AB_TOKEN_FILE`、`GATE_REJECT_LOG`、`GATE_MACHINE`。

## 路径约定与使用方式（请先读）

`tools/` 的 5 个脚本与 `test_check_v02.py` 基于上游子项目工具改编：**公开前已做脱敏命名改写**（去除内部主机/身份/登录/模型等字面，统一使用 `agent-N`、`agent-N-login`、`merge-login` 等通用占位与 `GATE_*` 环境变量前缀），因此 **不是上游 `tools/` 的逐字节副本**；只有 `rules/`（10 个文件）保持上游预生成派生包的逐字节原样、不在本仓改动。脚本内部路径约定仍沿用上游子项目布局，使用时请注意各脚本的路径约定与外部可用性：

| 脚本 | 作用 | 输入路径约定与用法 | 退出码 | 外部可用性 |
|---|---|---|---|---|
| `tools/gen_rules.py` | 从源规则层派生通用规则包（身份/登录名占位符化、真实项目清单移除、通用 `GATE_*` 环境归一、残留自检） | 需要包含源 `OWNERS` 与 `ops/hooks/...` 的**源仓库根**：`python tools/gen_rules.py --repo <源仓库根> [--out <输出目录>] [--config <脱敏配置.json>] [--check]`。默认输出到 `<源仓库根>/20-projects/v2-portable/dist/generic-rules`。源仓特有的字面补丁/内部模型名通过 `--config` JSON（`gate_patches`、`policy_patches`、`review_model_tokens`、`extra_replacements` 等）提供；`rules/` 是上游预生成的派生包副本，非本仓现场生成。 | `0` 成功/一致；`1` `--check` 发现漂移；`2` 输入错误或自检失败（不写盘） | 外部可用（需目标源仓具备源 `OWNERS`/`ops` 结构；源仓特有脱敏项需按自身源仓配 `--config`） |
| `tools/check.py` | 本地影子 check：分支命名、`OWNERS` 写权、append-only、文件大小/冲突标记、ledger、registry、merge 树重算、密钥特征等 | 在任意目标 git 仓库上运行：`python tools/check.py --repo <git仓库路径> --commit <sha> --actor <推送登录名> [--branch <分支名>]`，或用 `--range <base>..<head>`。 | `0` PASS（可含 WARN）；`1` FAIL；`2` 参数/读库错误 | 外部可直接用（在任意目标 git 仓库上指定 `--repo` 运行） |
| `tools/replay.py` | 对历史非 merge 提交回放 `check.py` 判据，对照提交是否已进入 main | `python tools/replay.py --repo <git仓库路径> [--limit 30] [--out <报告路径>]`（默认 `IDENTITIES` 为通用占位身份映射，可按你的身份调整） | `0` 完成（判读结果见输出统计） | 外部可直接用（指定 `--repo <git仓库路径>`） |
| `tools/smoke-generic.sh` | 用通用派生包在临时 bare 仓库实跑派生闸：16 个应过/应拒场景 + 1 项伪 curl 上报对照（共 17 项断言） | 脚本从 `<repo-root>/20-projects/v2-portable/dist/generic-rules/` 读派生包：`bash tools/smoke-generic.sh [repo-root]`（不传参数时按脚本所在目录向上三级推导） | `0` 全过（`PASS=17 FAIL=0`）；`1` 有不符合项；`2` 环境/前置失败 | 外部可直接用（按下方 staging 布局组装本仓 `rules/` 与 `tools/`） |
| `tools/smoke-gate.sh` | 对非脱环境的源闸跑 15 个应过/应拒场景（参考用脚本，临时 bare 仓库 + 只读复制的源策略） | 从 `<repo-root>` 根读取源 `OWNERS`、源 `ops/hooks/pre-receive-gate.sh` 与源 `ops/hooks/policy/*.txt`：`bash tools/smoke-gate.sh [repo-root]`。内置夹具为通用占位身份/示例项目（`agent-1..3`、`20-projects/example`、`20-projects/other`），运行前需按你的仓库 policy 调整 | `0` 全过（`PASS=15 FAIL=0`）；`1` 有不符合项；`2` 环境/前置失败 | 参考用（需源仓结构，且夹具身份/项目须与你的 `identities.txt`/`actors.txt`/`projects.txt` 匹配） |

### 在本暂存树布局下直接冒烟 `rules/` 派生包

无需修改脚本，在临时目录按上游相对布局组装本包 `rules/` 与 `tools/` 的只读副本即可：

```bash
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/20-projects/v2-portable/dist"
cp -r rules "$STAGE/20-projects/v2-portable/dist/generic-rules"
cp -r tools "$STAGE/20-projects/v2-portable/tools"

bash "$STAGE/20-projects/v2-portable/tools/smoke-generic.sh" "$STAGE"
# 预期末行：smoke-generic: PASS=17 FAIL=0 ...，退出码 0
rm -rf "$STAGE"
```

### 在 staging 布局下运行 `test_check_v02.py`

`test_check_v02.py` 的策略自检用例从测试文件向上三级找到仓库根并校验 `origin/main`（或 `HEAD`）中的 `OWNERS` 与 `ops/hooks/policy/*`，因此 staging 目录需包含一个种入 `rules/` 策略的临时 git 提交：

```bash
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/20-projects/v2-portable/dist"
cp -r rules "$STAGE/20-projects/v2-portable/dist/generic-rules"
cp -r tools "$STAGE/20-projects/v2-portable/tools"

git init -q -b main "$STAGE"
cp "$STAGE/20-projects/v2-portable/dist/generic-rules/OWNERS" "$STAGE/OWNERS"
mkdir -p "$STAGE/ops/hooks"
cp -r "$STAGE/20-projects/v2-portable/dist/generic-rules/ops/hooks/policy" "$STAGE/ops/hooks/"
git -C "$STAGE" -c core.autocrlf=false add OWNERS ops
git -C "$STAGE" -c core.autocrlf=false -c user.name=local-test -c user.email=test@localhost commit -qm "seed: generic policy"

(cd "$STAGE/20-projects/v2-portable/tools" && python -m unittest test_check_v02.py)
# 预期：Ran 7 tests ... OK，退出码 0
rm -rf "$STAGE"
```

更多贡献流程与硬规则见 `CONTRIBUTING.md`，漏洞私密报告方式见 `SECURITY.md`。

运行环境建议：Linux 或 Windows Git Bash（bash ≥ 5、git ≥ 2.38，merge 树重算依赖 `git merge-tree --write-tree`）。Python 脚本仅依赖标准库（Python 3）。

## 部署提示

1. 先部署 `OWNERS` 与 `ops/hooks/policy/*`，再启用服务端钩子，避免自检 fail-closed 锁住仓库。
2. 先把 `main` 初始内容 bootstrap 推入远端（首次无 hook 推送），再把派生闸复制为服务端仓库的 `hooks/pre-receive` 并确保可执行。
3. `rules/` 内的身份（`agent-1..`、`agent-N-login`）与示例项目（`20-projects/example`）均为占位符。正式使用前请基于你自己的源规则调整并重新生成，或在部署树中替换为真实账号映射后再跑 `smoke-generic.sh` 验证。
4. `GATE_REJECT_LOG` 默认指向 `/var/log/pre-receive-gate/reject.log`；若需落盘拒绝日志，请提前创建目录或显式设置该环境变量。

## Related projects

以下项目分布在 Git 供应链认证、agent 角色章程、agent 本地运行隔离与 agent 治理平台等相邻方向，侧重点各不相同：

| 项目 | 主要方向 | 与本项目的差别 |
|---|---|---|
| [gittuf](https://github.com/gittuf/gittuf) | 用签名命名空间策略保护 Git 引用与供应链完整性 | 侧重密码学签名与引用授权；本项目不替代签名体系，而是在推送入口按路径写权执法 |
| [sequoia-git](https://gitlab.com/sequoia-pgp/sequoia-git) | 基于 OpenPGP 证书的策略语言与提交认证（`sq-git`） | 围绕提交签名证书与策略文件认证；本项目围绕服务端推送者身份映射与目录级写权 |
| [agenraci](https://github.com/jing-ny/agenraci) | 人机团队 RACI 责任章程格式与 linter | 在章程文件层静态校验角色职责是否自洽；不直接拦截 `git push` |
| [OpenGantry](https://github.com/jeger-ai/opengantry) | 面向编码 agent 的本地运行边界、工作区保护与合并前验证 CLI | 侧重单个 agent 会话期的本地隔离与计划核对；本项目侧重多身份共享仓库的服务端强制写权 |
| [bernstein](https://github.com/sipyourdrink-ltd/bernstein) | policy as code、确定性调度与 hash-chain 审计的 agent 治理层 | 治理 agent 调度与审计链，不靠 git `pre-receive` 钩子 |
| [hive](https://github.com/hivecommons/hive) | work-governance plane、ACMM 权限矩阵，依托 GitHub App / rulesets | 面向托管 GitHub 的 App / rulesets 控制面；本项目面向自托管 Gitea 的服务端钩子 |

本项目的差异点组合：**自托管 Gitea `pre-receive` 唯一执法点**（fail-closed，本地 `check.py` 只作影子自查）+ **`OWNERS` 最长前缀写权**（多层级路径粒度授权，未覆盖即拒）+ **推送者身份注入**（服务端从 Gitea 推送登录名注入并映射到内部身份，不信客户端自报身份）+ **异源审方**（审方使用与写方不同来源的模型/后端独立审查，审报记录模型、后端与结论字段）。

## 许可

Apache License 2.0，版权：`Copyright 2026 jiketuozai`。全文见 `LICENSE`。

English version: see `README.en.md`.
