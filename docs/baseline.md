# baseline.md — 路线 B 基线快照（Step 0，脱敏摘要）

> 采集时间：2026-12-22（上游仓库干净工作树）。
> 用途：记录后续派生与对照检查开始前的坐标。以下为脱敏摘要，隐去主机名、内网地址、本机盘符路径与内部工具文件名。

## 坐标

| 项 | 值 |
|---|---|
| 源分支 | `origin/main`（2026-12-22 fetch，提交前缀 `efeda849`） |
| 源闸 `ops/hooks/pre-receive-gate.sh` sha256 | `c0c6ff1a156ae4cb7cd2cb9701696d3e42134534bbff5ba7133444b38761e7c5` |
| 源闸大小 | 131,617 字节 |

## 上游 `ops/` 源文件类别规模（采集时点）

基线时上游 `ops/` 下共 12 个文件，类别与规模如下（文件名已做通用化归类）：

| 类别 | 文件数 | 典型文件大小（字节） |
|---|---|---|
| 钩子与策略（`hooks/pre-receive-gate.sh`、`hooks/policy/*.txt`） | 7 | 闸本体 131,617 B；6 个 policy 文件各约 244–626 B |
| 摘要与推送辅助脚本 | 2 | 约 43.9 KB 与 7.2 KB |
| 合并器脚本 | 1 | 约 61.1 KB |
| 审方辅助脚本 | 1 | 约 23.5 KB |
| 哨兵/检查脚本 | 1 | 约 10.7 KB |

注：6 个 policy 文件的基线 sha256 前缀属于历史快照元数据，为避免哈希十六进制片段与身份子串偶合及保留内部基线噪声，脱敏版不再逐项转载；当前可核验的哈希以 `rules/manifest.json` 与 `sha256sum` 实测为准。

## 基线质量现状

- 基线时 `ops/` 目录内**没有针对 `pre-receive-gate.sh` 的专用测试文件**，仓库根也没有配置 CI 目录。这正是 Step 3–5 引入 `smoke-gate.sh` 与 `smoke-generic.sh` 的动机。
- 基线工作树与外部文件共享目录相互独立，测试均在临时 bare 仓库中进行，不依赖外部 NAS 可达性。

## 复现方法

在任意上游源仓库干净工作树中执行：

```bash
git rev-parse origin/main
sha256sum ops/hooks/pre-receive-gate.sh        # Linux / Git Bash
wc -c ops/hooks/pre-receive-gate.sh
ls -l ops/hooks/policy/*.txt
```
