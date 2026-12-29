# generic-rules — 通用规则层派生包（GENERATED）

> 本目录由 `tools/gen_rules.py` 从上游仓库规则层派生，**不要手改**；
> 改上游源（`OWNERS`、`ops/hooks/pre-receive-gate.sh`、`ops/hooks/policy/*.txt`）后重跑生成。
> 内容指纹见 `manifest.json`。生成器本体在源仓库的项目目录 `tools/gen_rules.py`（派生包内不含生成器，
> 需回到源仓库、在仓库根执行 `python <项目目录>/tools/gen_rules.py --repo .`）。

## 含什么

- `OWNERS`
- `ops/hooks/pre-receive-gate.sh` —— 现役闸的**脱环境补丁副本**：改环境默认值/标识（总线 URL/token、
  日志路径、主机名、示例 IP）与注释；**唯一判据差异**：workspace 指针正则由固定 IP 泛化为任意 `<host>`（放宽），
  其余判据未改；本包**不含** bus 上报默认地址与仓库特有配置
- `ops/hooks/policy/{actors,identities,limits,projects,append-only,secret-allowlist}.txt`
- `manifest.json` —— 输入/输出文件 sha256（输入按 LF 归一后内容计算）、生成器版本、去个人化计数（不含原始标识）

## 去个人化处理

- 身份名与登录名映射为占位符（`agent-1..`、`agent-1-login`、`merge-login`、`review-login`、`admin-login`）
- `projects.txt` 真实项目清单移除，保留一条示例行 `20-projects/example`
- 闸的环境默认值改为中性值：`GATE_AB_URL` 默认空（不报总线）、`GATE_AB_TOKEN_FILE`、`GATE_REJECT_LOG`、`GATE_MACHINE`
- 注释里的环境名/称谓改为通用词；闸注释里的内部审方模型名（6 个拼写，含带点/缩写的变体）替换为 `review-model-a..f`（审报轮次标签保留，无个人标识）
- 闸与 `ops/hooks/policy/*.txt` 注释里的内网主机缩写、凭据文件路径、宿主机路径改为中性词（`GATE_PATCHES` / `POLICY_PATCHES` 精确计数断言，失配即报错不写盘）
- 生成器自检覆盖全部 10 个产物（含本 README 与 manifest），不得出现原始身份名/登录名/项目 slug/环境标识/内部模型名/主机缩写/凭据路径，命中即失败

## 怎么用（在**源仓库根**执行）

```bash
# 漂移自检（不改文件；有差异退出 1）
python <项目目录>/tools/gen_rules.py --repo . --check
# 重新生成
python <项目目录>/tools/gen_rules.py --repo .
```

## 冒烟

`<项目目录>/tools/smoke-generic.sh` 用本派生包在临时 bare 仓库里实跑闸（应过/应拒场景）。
