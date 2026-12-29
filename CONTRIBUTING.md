# 贡献指南

感谢关注本仓库。本仓是上游治理仓库 `20-projects/v2-portable/` 的 open-core 公开成品树，动手前请先阅读 `README.md` 的边界、外部可用性与路径约定。

## 怎么提 Issue

- 到 GitHub Issues 页面新建 issue：缺陷报告用 **Bug report** 模板，功能建议用 **Feature request** 模板。
- 缺陷报告请填全必填项：版本/tag、运行环境（OS + bash + git + python 版本）、复现步骤、期望结果与实际结果。日志请先脱敏（移除内网地址、账号、路径与凭据）。
- **安全漏洞不要开公开 issue**，请按 `SECURITY.md` 通过 GitHub Security Advisories 私密报告。

## 怎么提 Pull Request

1. Fork 本仓库，从最新 `main` 切出主题分支，一个 PR 只解决一个明确问题。
2. 在 PR 描述中写清动机、改动范围、验证命令与输出；关联相关 issue。
3. 涉及行为、脚本、规则或文档结构的改动，同步更新 `CHANGELOG.md`。
4. CI（`smoke-generic.sh` 17 项断言与 `test_check_v02.py` 单元测试）必须通过。
5. **AI 辅助贡献必须声明**：使用 AI 生成或辅助修改代码、测试、规则或文档时，请在 PR 描述中写明 AI 参与的部分与人工核对方式；未声明的 AI 代写提交可能被退回。

## 本地怎么跑测试（staging 布局）

`tools/` 内脚本按上游布局定位派生包（文件路径约定保持不变；内容已做公开脱敏命名改写，非上游逐字节副本）。请在本仓根目录（含 `rules/` 与 `tools/` 的目录）用 Git Bash / Linux bash 执行以下完整片段：

```bash
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/20-projects/v2-portable/dist"
cp -r rules "$STAGE/20-projects/v2-portable/dist/generic-rules"
cp -r tools "$STAGE/20-projects/v2-portable/tools"

# 供 test_check_v02.py 的 validate_policy_ref 校验临时 HEAD 中的策略文件
git init -q -b main "$STAGE"
cp "$STAGE/20-projects/v2-portable/dist/generic-rules/OWNERS" "$STAGE/OWNERS"
mkdir -p "$STAGE/ops/hooks"
cp -r "$STAGE/20-projects/v2-portable/dist/generic-rules/ops/hooks/policy" "$STAGE/ops/hooks/"
git -C "$STAGE" -c core.autocrlf=false add OWNERS ops
git -C "$STAGE" -c core.autocrlf=false -c user.name=local-test -c user.email=test@localhost commit -qm "seed: generic policy"

(
  cd "$STAGE/20-projects/v2-portable"
  bash tools/smoke-generic.sh
)
(
  cd "$STAGE/20-projects/v2-portable/tools"
  python -m unittest test_check_v02.py
)
rm -rf "$STAGE"
```

预期结果：

- `bash tools/smoke-generic.sh` 退出码 `0`，末行含 `PASS=17 FAIL=0`；
- `python -m unittest test_check_v02.py` 退出码 `0`，输出 `Ran 7 tests` 与 `OK`。

## 硬规则（必读）

1. **`rules/` 是上游派生包逐字节副本，`tools/` 已做公开脱敏命名改写（非上游逐字节副本）**：`rules/` 的 10 个文件来自上游 `dist/generic-rules/`，**禁止在本仓改动**，任何改动都必须保持其与上游 `manifest.json` / 派生输出 sha256 一致。`tools/` 的 6 个文件（5 个脚本 + `test_check_v02.py`）在上游 `tools/` 基础上做了通用命名脱敏与配置化（如 `gen_rules.py` 的 `--config` 外部补丁配置），不是上游逐字节副本；在本仓修改 `tools/` 或文档时，必须保持零内部字面（不得引入真实主机/IP/内部身份登录/内部模型与产品名），并保证 `smoke-generic.sh` 与 `unittest` 通过、同步更新 `CHANGELOG.md`。
2. **外部可用性边界**：`check.py`、`replay.py`、`smoke-generic.sh` 可在自有仓库/本仓 staging 布局直接使用；`gen_rules.py` 需要源仓 `OWNERS`/`ops` 结构（源仓特有脱敏规则经 `--config` 提供）；`smoke-gate.sh` 为参考用脚本，需要源仓结构且需先按你的仓库 policy 调整夹具身份与项目名。
3. **AI 辅助声明**：见上文 PR 要求第 5 条；issue 中的 AI 辅助分析结论也请注明并附上人工复现证据。
