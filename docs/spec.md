# spec.md — 推闸判据清单（v0.2，脱敏版）

> 来源：上游 `ops/hooks/pre-receive-gate.sh` 与 `ops/hooks/policy/*`。
> 用途：作为本地影子 `check`（`tools/check.py`）的判据底稿；`check` 不改服务端闸，也不是服务端执法点。

## 一、判据分组

| # | 判据 | 说明 |
|---|---|---|
| 1 | policy 自检（fail-closed） | `OWNERS`、`limits` 或必需 policy 文件缺失、格式错误 → 拒；任何更新 `main` 的推送先对目标 `main` 树做 policy 自检 |
| 2 | 分支生命周期 | 合法命名（`identity/<id>`、`agent/<id>/<slug>`、`refs/archive/*`、`main`、`review/<slug>` 等按策略配置）；任务分支限额（默认每身份与全仓上限由 `limits.txt` 规定）；禁 force push（含 force-with-lease）；删除任务分支需写归档证据（`refs/archive/*`） |
| 3 | `OWNERS` 写权 | 最长前缀匹配，未覆盖即拒；层别含 `rule`、`human`、`self`、`review`、`merge`、`any`、`ledger`、`project`、`registry` |
| 4 | 内容 lint | 冲突标记、`append-only` 区禁丢行或改写、单文件 ≤ 5,242,880 B、密钥特征扫描（含新增文件全文与改动行状态机，`secret-allowlist.txt` 可豁免） |
| 5 | `main` 保护 | 只接受 merge（或显式授权的管理员应急通道）；merge 提交须为双父；merge 结果树须等于 `git merge-tree --write-tree` 干净重算结果；检测任务线「取侧回滚」；禁历史重写 |
| 6 | 逐提交校验 | 每个提交与其父提交逐对检查，防止「前一个提交写入、后一个提交删除」绕过单提交检查 |
| 7 | `ledger` 层 | 每个提交带非空 `Ledger-Provenance: <一手证据>` 尾注、只改不删，单提交改动与删除行数受 `limits.txt` 上限约束 |
| 8 | `registry` 层（自助登记新项目） | 同一提交完成：① `projects.txt` 末尾追加一行 `20-projects/<slug><TAB><本人身份>`（只许追加，不改旧行）；② 新建项目 `README.md`（含 `workspace:` 指针行）与非空 `CHANGELOG.md`；③ `20-projects/README.md` 清单新增对应行。owner 必须等于推送者本人，单提交最多 1 个新项目，slug 不与既有或历史登记冲突 |
| 9 | 审核与审方通道 | 规则层 / 高风险改动走异源审方；`review` 角色仅能走 `review/<slug>` 审报通道，不能写普通业务分支或绕过写权层别 |
| 10 | 推送者身份映射 | 服务端注入的登录名 → `actors.txt` / `identities.txt` → 角色与身份；未登记推送者 fail-closed。本地 `check` 用 `--actor <登录名>` 参数模拟该注入值 |

## 二、单机 `check` 覆盖范围（v0.2）

- **写权**：给定推送者登录名、改动文件清单与 old/new 树，按 `OWNERS` 最长前缀判归属与层别；`self` 层的 `{id}` 必须等于推送者本人身份。
- **append-only 丢行**：比对 old→new 对应文件，检测删除或改写旧行。
- **文件大小与冲突标记**：检测超过 `max_file_size_bytes` 的文件，以及冲突标记行（`<<<<<<<` / `>>>>>>>`，不单独把 `=======` 判为冲突以免误伤 setext 标题）。
- **ledger**：`Ledger-Provenance:` 尾注存在且非空、改动/删除行数上限（近似按 `git diff --numstat`）。
- **registry**：骨架齐全、只追加、owner 为本人、单提交最多 1 个新项目。
- **分支命名与限额**：校验命名合法性；本地分支计数与非快进只给 WARN（不参与 verdict），硬限额由服务端钩子执行。
- **merge 树重算**：双父 merge 用 `git merge-tree --write-tree` 重算干净合并树，OID 与提交树不一致 → FAIL（需 git ≥ 2.38，命令不可用即 fail-closed）。
- **取侧回滚**：结果 blob 等于第一父且另一父相对 merge-base 改过该路径时纳入写权审查；落在 append-only 区直接 FAIL。
- **密钥扫描**：新增文件扫全文、改动文件扫新增行、扫提交说明；命中 `secret-allowlist.txt` 的条目跳过。
- **policy 格式自检**：仅当 `--branch main` 且提交触及 `OWNERS` / `ops/hooks/policy/` 时对 head 树执行。

退出码：`0` = 全部 PASS（允许 WARN）；`1` = 存在 FAIL；`2` = 参数或读取仓库错误。

## 三、已知不覆盖边界（服务端语境专属）

- **归档 ref 证据**：本地无远端 ref 删除事件，只记录边界，不模拟归档 ref 校验。
- **分支限额全局计数与非快进硬拒**：本地只对本仓 `refs/heads/agent/` 计数给 WARN；真正的远端分支计数与 force push 拒绝由服务端钩子执行。
- **Gitea 注入身份**：本地用 `--actor` 模拟，真实注入值以服务端为准。
- **二进制 blob 密钥扫描**：二进制 diff 无文本 +/- 行，靠 5 MB 大小上限与 `OWNERS` 写权兜底（与服务端闸一致）。
- **merge 自带文件的密钥扫描**：与第二父 blob 相同的新路径在逐提交比较中视为父侧已校验内容（父侧提交会各自单独校验）。

## 四、历史验证摘要

- Step 2 对照回放：v0.1 基线为 PASS=39 FAIL=1（唯一 FAIL 为 owner 登记时间差导致的策略快照口径差，详见 `step2-report.md`）；v0.2 扩展判据后样本集变化下为 PASS=32 FAIL=3 SKIP=5（不同样本区间，不可直接横比）。
- Step 3 源闸冒烟（临时 bare 仓库 15 场景）：PASS=15 FAIL=0（见 `step3-report.md`）。
- Step 5 通用包端到端冒烟（只用派生包 16 个闸场景 + 1 项伪 curl 对照）：PASS=17 FAIL=0（见 `step5-report.md`）。

## 五、派生包与脱环境闸（当前形态）

- 派生包共 **10 个文件**：`OWNERS`、`README.md`、`manifest.json`、`ops/hooks/pre-receive-gate.sh` 与 `ops/hooks/policy/` 下 6 个 `.txt`。
- **唯一判据差异**：`workspace:` 指针正则由固定内网地址泛化为任意 `<host>`（`\\<host>\ws\projects\<slug>` 或 `/workspace/projects/<slug>`）。其余补丁只改环境默认值、标识与注释，不改判据。
- **环境变量参数化**：`GATE_AB_URL`（默认空 = 不发上报；空时直接返回、不调 curl）、`GATE_AB_TOKEN_FILE`、`GATE_REJECT_LOG`、`GATE_MACHINE`（写入 JSON 前做安全过滤）。
- **补丁 fail-closed**：显式补丁表逐条带期望出现次数，任一条计数不符即报错退出（exit 2）且不写盘；派生闸首行保留 `#!/usr/bin/env bash` shebang，`GENERATED` 横幅插在其后。
- **生成器自检**：覆盖全部 10 个产物（含 README 与 manifest），按字面子串黑名单与内部模型名兜底正则做残留扫描，命中即 exit 2 不写盘。
- **`projects.txt` 输入校验**：第一列须匹配 `^20-projects/[a-z0-9][a-z0-9-]*$` 且每行两列；输入读取异常收口为 exit 2。
- **`--check` 漂移检测**：比对 10 个预期文件（含 `manifest.json` 自身），发现缺失或内容漂移时列出文件名并返回 rc=1，不写文件；不检查输出目录里的多余文件。
