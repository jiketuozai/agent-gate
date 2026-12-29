# Step 5 报告 — 派生包纳入脱环境闸 + 通用包端到端冒烟（脱敏版）

- 日期：2026-12-22（记录 v0.2 定稿与两轮盲审修订闭环；后续小版本演进见文末说明）
- 测试环境：Windows + Git Bash 5.3.20（x86_64-pc-cygwin）+ git 2.56.1.windows.2 + Python 3 标准库
- 审方轮次：r1 异源审方判 FAIL（阻断 A1–A4 + 建议 B1–B8）→ 修订 → r2 判 FAIL（阻断 A-1 模型名变体漏脱敏 + 建议 B-1～B-4）→ 修订后全部条目闭环。内部审方模型名一律记为 `review-model-*`，不列原名。

## 一、这一步改了什么

| # | 改动 | 对应位置 |
|---|---|---|
| 1 | 生成器从仅处理配置层扩展为把源闸 `ops/hooks/pre-receive-gate.sh` 的**脱环境补丁副本**纳入派生包（第 10 个产物），带 GENERATED 横幅与内部模型名中性化；**唯一判据差异**是 workspace 指针正则从固定地址泛化为任意 `<host>`（放宽） | `tools/gen_rules.py`、`rules/ops/hooks/pre-receive-gate.sh` |
| 2 | 自检加严：覆盖全部 10 个产物的**字面子串**扫描；黑名单含内部环境标识与内部模型名，另有模型名正则兜底；`projects.txt` 第一列严格校验；读源异常 exit 2；`--check` 读产物异常记「读取失败」并 rc=1；派生闸首行保留 shebang | `tools/gen_rules.py` |
| 3 | 新增通用包端到端冒烟脚本：只用派生包（通用身份/登录/示例项目）在临时 bare 仓库实跑派生闸，含 16 个闸场景 + 1 项伪 curl 对照 | `tools/smoke-generic.sh` |
| 4 | 清理 Step 3 / Step 4 审报非阻断建议（here-string 替代管道 grep、trap 先 cd 再删、文档措辞与计数对齐等） | 测试脚本与 docs |

## 二、闸脱环境补丁分组（语义摘要）

`GATE_PATCHES` 与 `POLICY_PATCHES` 的每条补丁都是 `(旧串, 新串, 期望次数)` 结构：任一条在源文件中实际出现次数与期望不符 → `die(2)` 退出且不写盘（源闸变化时拒绝静默套错补丁）。下表为语义分组摘要，序号不保证与数组下标一一对应（旧串中的内部标识已省略，避免在文档中复述私有信息）。

| 分组 | 类别 | 源闸内容类型（摘要） | 派生通用版 |
|---|---|---|---|
| 1 | 头注释 | 含内部仓名的 pre-receive 头注释 | 通用 `# pre-receive gate (generic)` 注释 |
| 2 | 总线地址 | 环境变量回退到内部 HTTP 总线地址 | `GATE_AB_URL` 默认空字符串 |
| 3 | 上报 token 路径 | 环境变量回退到内部 token 文件路径 | `GATE_AB_TOKEN_FILE`（中性默认路径） |
| 4 | 上报守卫 | `emit_reject` 原有条数守卫 | 追加 `[ -n "$AB_URL" ]` 非空守卫：空地址直接返回，只影响上报，不影响判定与退出码 |
| 5 | 上报 JSON | 机器名写死为内部主机名 | `"machine"` 取 `${GATE_MACHINE:-host}` 并过 `_san` 过滤 |
| 6 | 临时文件 | 临时文件名前缀含内部标识 | 中性 `gate-` 前缀 |
| 7 | 日志路径注释 | 注释引用内部容器/宿主日志目录 | 通用 `/var/log/pre-receive-gate/reject.log`（可由 `GATE_REJECT_LOG` 覆盖） |
| 8 | 日志环境变量 | 环境变量名带内部前缀、默认路径为内部路径 | `GATE_REJECT_LOG` + 中性默认路径 |
| 9 | 内部脚本引用 | 注释引用内部合并器脚本文件名 | 改为通用「merge 脚本」 |
| 10 | 本机绝对路径注释 | 注释含内部工作树绝对路径 | 中性化为 `OWNERS` |
| 11–12 | 指针提示文案 | 注释与报错文案中的固定内网 UNC 路径 | `\\<host>\ws\projects\...` |
| 13 | **判据放宽** | workspace 指针 grep 正则限定固定 IP | 泛化为任意单段 `<host>`（`\\<host>\ws…`） |
| 14 | **判据放宽** | 既有项目保留指针检查 `ptre` 的同款固定 IP 正则 | 同 #13 泛化为任意 `<host>` |
| 15 | 示例项目路径 | 注释引用私有业务项目子路径 | `20-projects/<slug>/sub/README.md` |
| 16 | 内部目录注释 | 注释点名内部仓目录说明 | 保留通用目录名，去掉内部修饰 |
| 17 | 通用 token 边界替换 | 身份/登录名/内部仓名/称谓（非数组补丁） | 边界正则长词优先替换为 `agent-N`、`agent-N-login`、`*-login` 或通用词 |
| 18 | 模型名中性化 | 源闸审报注释中的内部模型名拼写（含带点、连字符、缩写变体，共 6 种写法，合计约 60 处、去重约 50 行注释） | 统一替换为 `review-model-a` … `review-model-f`；审报轮次标签（如「三审 r2」）保留，不含个人或环境标识 |

**自检黑名单与正则**：覆盖全部 10 个产物，扫描原身份/登录/真实项目 slug、内部环境前缀与内网地址/主机标识、上述模型名拼写；另用兜底正则（忽略大小写匹配内部模型家族词根）扫描全部产物。命中即在 stderr 列出 `文件: 命中项` 并以 exit 2 退出、不写盘。

**shebang 顺序**：派生闸首行必须为 `#!/usr/bin/env bash`，`GENERATED` 横幅插在第 2 行。早期版本曾因把横幅放到首行导致 Git 报 `cannot spawn hooks/pre-receive`，已修复并写入 `smoke-generic.sh` 前置断言。

## 三、验证证据与冒烟设计（历史快照）

v0.2 定稿时的实测记录（后续补丁数与计数随规则演进，以当前 `manifest.json` 为准）：
- 生成与 `--check`：生成 10 文件且自检一致时返回 OK、rc=0；源闸变化或残留标识时 fail-closed。
- 通用包端到端冒烟：`bash tools/smoke-generic.sh` 输出 `smoke-generic: PASS=17 FAIL=0`，且 `reject_log_lines=14 curl_empty_calls=0 curl_ctrl_calls=2`。

### 通用包冒烟场景（G01–G17）

身份占位：`agent-1..4` / `agent-N-login`，合并器 `merge-login`，审方 `review-login`，管理员 `admin-login`，示例项目 `20-projects/example`。环境变量走临时配置：`GATE_AB_URL=""`、`GATE_AB_TOKEN_FILE` 指向可读假 token、`GATE_REJECT_LOG` 指向临时目录、`GATE_MACHINE=smoke-host`。

- **应过（5 项）**：
  - G01 `agent-1` 改自己有写权的项目；
  - G02 `agent-2` 追加根 `CHANGELOG.md`；
  - G12 `agent-3` 自助登记新项目 `demo`（带通用 `\\<fileserver>\ws\projects\demo` 指针），专门验证 **#13** registry 新项目泛化指针校验；
  - G14 `merge-login` 合任务线到 `main`；
  - G15 `admin-login` 应急快进直推 `main`。
- **应拒（11 项）**：G03 改 `OWNERS`；G04 改 `policy/limits.txt`；G05 改他人项目；G06 registry 未登记 slug 清单行；G07 写他人会话目录；G08 未登记推送者；G09 普通写方直推 `main`；G10 冲突标记；G11 改 append-only 旧行；G13 登记新项目缺 workspace 指针；**G16 既有项目 `example` 删掉 `workspace:` 指针行 → 拒（专门验证 #14 `ptre` 泛化正则生效）**。
  - G16 的断言意义：若 #14 退回固定 IP 正则，非固定 IP 的项目指针检查会被跳过，删除指针的场景会被错误接受，测试随之失败。
- **G17 伪 curl 对照**：在 `PATH` 前置一个只写日志并 `exit 7` 的假 `curl` 脚本。主流程 `GATE_AB_URL=""` 下假 curl 日志为 **0 行**（`curl_empty_calls=0`）；随后将 `GATE_AB_URL` 设为非空本地测试地址再推送一次应拒用例，假 curl 被调用 **2 次**（首投 + 降级重投，`curl_ctrl_calls=2`）且推送返回非 0 —— 证明「空 URL 零调用」不是空转。
- **拒绝日志断言**：`GATE_REJECT_LOG` 覆盖生效，实测日志 **14 行** = 11 个应拒场景写 12 行（G08 未登记推送者产生 2 条错误输出）+ G17 非空 URL 对照写 2 条；脚本阈值为 `≥11`。

### 生成器负面用例（均在临时源副本上执行）

| 用例 | 预期与实测结果 |
|---|---|
| 输出目录缺文件时跑 `--check` | 输出 `FAIL` + 缺文件列表，rc=1 |
| 篡改输出副本 `README.md` 后跑 `--check` | 输出 `FAIL` + `内容漂移：README.md`，rc=1 |
| 临时源 `OWNERS` 注入未映射的真实项目 slug | 去个人化自检失败，rc=2，不创建输出目录 |
| `projects.txt` 追加非法格式行 | 报第一列不合规，rc=2，不写盘 |

## 四、审报处置摘要（r1 / r2 闭环要点）

- **措辞与判据一致（A1）**：所有文档、README 与生成器注释统一明确「唯一判据差异是 workspace 指针正则放宽为任意 `<host>`」。
- **空 URL 真断言（A2）**：加入伪 curl 与标记日志，证明空 URL 零调用、非空 URL 确实触发上报尝试。
- **G16 补测（A3）**：专门覆盖既有项目保留指针 `ptre` 的泛化正则。
- **数字与表格口径（A4 / B-1 / B-3）**：修正 diff 增删行数与模型名变体计数，表格注明语义分组而非数组下标，并同步更新场景数为 16 闸场景 + 1 curl 对照 = PASS=17。
- **全目录扫描与模型变体兜底（B2 / B6 / A-1）**：前置断言从只扫闸改为 `grep -rqE` 扫整个派生目录；首轮替换后审方发现带点/缩写变体漏网，补齐 6 种拼写映射 `review-model-a..f` 与模型词根正则自检后重生成，派生目录模型名 grep 0 命中。
- **稳健性细节（B3 / B5 / B7 等）**：`SMOKE_DUMP` 输出防管道失败；`GATE_MACHINE` 写入 JSON 前过 `_san`；`--check` 的 `read_bytes()` 捕获 `OSError` 记为「读取失败」走 rc=1；`projects.txt` 列格式严格正则校验。

## 五、边界与未覆盖（如实声明）

- 历史验证在 Git Bash 环境完成；Linux 容器内的 git 版本、真实 HTTP 总线上报成功路径与真实凭据未在本包中实测（属部署方环境）。
- `GATE_REJECT_LOG` 默认目录 `/var/log/pre-receive-gate/` 需事先存在才会落盘（目录不存在时静默跳过写日志）；部署方需自建目录或设置该环境变量。
- workspace 指针已放宽为任意 `<host>`；若部署方要限定自有主机，需自行收紧源规则后再生成。
- 派生闸注释保留审报轮次标签（无个人/环境标识），模型名已中性化为 `review-model-a..f`。
- `rules/` 的 `OWNERS` 保留了通用目录骨架层别（如 `AGENTS.md`、`docs/**` 等条目），属于规则模板而非个人标识；部署方按自身仓库结构修改源 `OWNERS` 后重生成。
- `--check` 只比 10 个预期文件，不检查输出目录多余文件。
- 本包不含 CI 配置、容器一键 demo 或打包安装器；源闸冒烟 `smoke-gate.sh` 需要带源 `OWNERS` 与源 `ops/` 的上游源树。

## 六、怎么跑

```bash
# 通用包端到端冒烟（需要 <根>/20-projects/v2-portable/dist/generic-rules 布局，见 README）
bash 20-projects/v2-portable/tools/smoke-generic.sh [repo-root]

# 源闸冒烟（需要带源 OWNERS 与源 ops/hooks 的上游源树）
bash 20-projects/v2-portable/tools/smoke-gate.sh [源仓库根]

# 生成器（在带源 OWNERS 与源 ops/ 的上游源仓库根）
python tools/gen_rules.py --repo <源仓库根> --check
python tools/gen_rules.py --repo <源仓库根> --out <输出目录>
```
