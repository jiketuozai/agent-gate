# Step 4 报告 · 通用规则层生成器（从源规则派生，不手抄，脱敏版）

- 日期：2026-12-22（本文记录 Step 4 初版 v0.1 设计，文末附 Step 5 演进追记）
- 工具：上游 `gen_rules.py`（本包 `tools/gen_rules.py` 为其演进版本，仅依赖 Python 标准库）
- 输入源（只读）：源仓库根 `OWNERS` + `ops/hooks/policy/{actors,identities,limits,projects,append-only,secret-allowlist}.txt`

## 做什么

1. **读源**：读取源规则文件并以 LF 归一后计算输入 sha256，记入 `manifest.json` 的 `inputs`。
2. **去个人化（只换标识，不改规则语义）**：
   - `identities.txt` 第 i 行身份映射为 `agent-<i>`，对应登录名映射为 `agent-<i>-login`（按出现顺序，确定性映射）。
   - `actors.txt` 中角色登录名映射为 `merge-login` / `review-login` / `admin-login`。
   - `projects.txt` 真实项目清单移除，保留注释头与一条示例行 `20-projects/example`（配 `agent-1`）。
   - 注释中的内部仓名与环境称谓替换为通用词（如 `repo`、`仓库所有者`）。
   - 标识替换按 ASCII 标识符边界（长 token 优先），`limits.txt` 的 `identity_branches` 同步映射。
   - `projects.txt` 每行须为两列且第一列匹配 `^20-projects/<slug>$`（slug 形如 `[a-z0-9][a-z0-9-]*`），否则 fail-closed（exit 2）。
   - 产物内不写上游私有项目路径，避免项目 slug 自我残留。
3. **fail-closed 自检（exit 2，不写盘）**：覆盖全部派生产物（含生成的 `README.md` 与 `manifest.json`），若残留任一原始身份名、登录名、真实项目 slug、环境标识或称谓即报错退出 2；`identities.txt` 无数据行同样 exit 2；另校验 `identity_branches` 与 `identities.txt` 数据行集合一致。
4. **内容寻址 `manifest.json`**：只记录输入/输出 sha256、生成器版本与计数（身份数、角色数、移除项目数等），不含时间戳、commit 号或原始标识——同源重跑字节级稳定。`outputs` 记录除 `manifest.json` 自身以外其余产物的哈希。
5. **漂移自检 `--check`**：按当前源重算并与输出目录逐文件比对；缺文件或内容不一致时列出漂移文件并返回 rc=1（不写文件），全部一致时返回 rc=0。退出码约定：`0` 成功/一致、`1` 漂移、`2` 输入错误或自检失败。`--out` 相对路径按 `--repo` 解析，绝对路径原样使用。

## 验证方法（初版实测口径）

- 正常生成与 `--check`：初版（9 文件阶段）生成成功，`--check` 输出 `OK（9 个文件与源一致，含 manifest.json；…）`，rc=0。
- 篡改测试：把输出复制到临时目录，向 `OWNERS` 追加一行 → `--check` 报 `FAIL … 内容漂移：OWNERS`、rc=1；篡改 `manifest.json` 同样报内容漂移。
- 泄漏自检测试：在临时源副本中向 `projects.txt` 写入未映射的真实 slug 测试行或不合规行 → 生成器自检失败或格式校验失败，返回 **rc=2**，且不创建/不修改输出目录。
- 产物泄漏扫描：对派生目录全文件 grep 原始身份名、登录名前缀、真实私有项目 slug、内部环境名与称谓 → **0 命中**（当前版本的自检词表已扩展至 10 个产物，见 `step5-report.md`）。

## 产物清单（当前 10 文件版对应关系）

| `rules/` 内文件 | 说明 |
|---|---|
| `README.md` | 派生包说明、重跑与自检命令（由生成器生成） |
| `manifest.json` | 输入/输出 sha256（不含自身）、计数与生成器版本 |
| `OWNERS` | 去个人化写权表（身份与层别映射到占位符，规则结构同源） |
| `ops/hooks/policy/actors.txt` | 角色登录名占位符（`merge-login` / `review-login` / `admin-login`） |
| `ops/hooks/policy/identities.txt` | `agent-1..` 与 `agent-N-login` |
| `ops/hooks/policy/limits.txt` | 限额参数原样保留，`identity_branches` 映射为占位身份 |
| `ops/hooks/policy/projects.txt` | 注释头 + 示例行 `20-projects/example`，真实项目清单移除 |
| `ops/hooks/policy/append-only.txt` | 原样保留 + 生成头说明 |
| `ops/hooks/policy/secret-allowlist.txt` | 原样保留 + 生成头说明 |
| `ops/hooks/pre-receive-gate.sh` | 现役源闸的脱环境补丁副本（Step 5 新增的第 10 个产物） |

## 边界与说明

- **生成器是派生器而非规则源**：它不发明新规则，而是从包含 `OWNERS` 与 `ops/hooks/` 的源仓库读取真源生成。因此开源包中的 `rules/` 是已生成好的派生包，重生成需要一个包含源 `OWNERS` 与 `ops/hooks/` 的上游源仓库作为 `--repo`。
- **占位符不是最终账号**：派生包里的 `agent-N` 与 `*-login` 为占位身份。部署方替换为真实账号映射后，应重新运行冒烟确认写权行为。
- **行尾口径**：生成器读取源文本时统一按 LF 归一（源为 LF 时与源逐字节相同）；`--check` 对 CRLF 有容忍处理，输出目录文件按字节比对。
- **`--check` 范围**：只比对 10 个预期文件的内容/缺失，不检查输出目录里是否存在多余文件。
- 末行换行等源文件细节以生成器实测处理为准；若源文件变了导致补丁期望计数不符，生成器 fail-closed 退出并提示重生成适配。

## 怎么跑（在源仓库根或有源 `OWNERS` + `ops/` 的目录）

```bash
python tools/gen_rules.py --repo <源仓库根>                 # 生成派生包（默认输出 <源仓库根>/20-projects/v2-portable/dist/generic-rules）
python tools/gen_rules.py --repo <源仓库根> --out <输出目录> # 指定输出目录
python tools/gen_rules.py --repo <源仓库根> --check          # 漂移自检（0=一致，1=漂移，2=输入/自检错）
```
