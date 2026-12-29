# 更新日志

## v0.1.0（2026-12-29）

首个 open-core 公开建仓版本：

- `LICENSE`：Apache License 2.0。
- `rules/`：10 个通用规则派生文件（`OWNERS`、派生 `pre-receive` 闸、6 个 policy 文件、`README.md`、`manifest.json`），与上游派生输出逐字节一致，公开前脱敏未改动（sha256 与 `manifest.json` 一致）。
- `tools/`：5 个工具脚本（`check.py`、`replay.py`、`gen_rules.py`、`smoke-gate.sh`、`smoke-generic.sh`）与 `test_check_v02.py`（7 个单元测试）。**公开前已做脱敏命名改写，不再是上游 `tools/` 的逐字节副本**：内部身份/登录名、项目名、主机/内网 IP、路径与模型/产品字面统一替换为 `agent-N`、`agent-N-login`、`merge-login`、`review-login`、`admin-login`、`fileserver` 等通用占位；`gen_rules.py` 内置通用 `GATE_*` 环境变量归一与 workspace 指针 IP 泛化，源仓特有的显式补丁、模型名映射与额外禁词改为通过 `--config` JSON 配置；`smoke-gate.sh` 夹具改为通用占位身份/示例项目并标注参考用；`check.py` 的 workspace 指针正则同步泛化为任意 `<host>`；`replay.py` 默认身份映射改为通用占位。
- `docs/`：脱敏后的规格说明、基线与各阶段验证报告（目前仅中文），并同步 `tools/` 非上游逐字节副本的口径。
- `README.md` / `README.en.md`：补充外部可用性说明、staging 测试方法、文档语言说明与同类项目对比；同步说明 `tools/` 已脱敏命名改写、`rules/` 仍为未改动的派生包。
- 社区与 CI：新增 `CONTRIBUTING.md`、`SECURITY.md`、Issue / PR 模板、`.gitattributes` 与 GitHub Actions CI（`smoke-generic.sh` + `unittest`）。

补充说明：v0.1.0 建仓初稿曾表述 `tools/` 与上游逐字节一致；在正式公开前为满足零内部字面要求，对 `tools/` 做了上述通用化改写并复测通过（staging 下 `smoke-generic.sh` `PASS=17 FAIL=0`、`test_check_v02.py` 7 用例 OK），`rules/` 10 文件保持不变。
