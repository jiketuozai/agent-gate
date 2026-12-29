## 改动说明

<!-- 做了什么、为什么做、关联哪个 issue -->

## 自查清单

- [ ] 已在 staging 布局下跑过 `bash tools/smoke-generic.sh`（结果 `PASS=17 FAIL=0`，rc=0）
- [ ] 已在 staging 布局下跑过 `python -m unittest test_check_v02.py`（结果 OK，rc=0）
- 文件口径（`rules/` 为上游派生包逐字节副本；`tools/` 已做公开脱敏命名改写，非上游逐字节副本）：
  - [ ] 未改动 `rules/`
  - [ ] 改动了 `tools/`（已保持零内部字面并通过上述测试，且未触碰 `rules/`）
- [ ] 已更新 `CHANGELOG.md`（若未更新，请说明原因：<!-- -->）

## 字节 / 脱敏说明

<!-- 若涉及 rules/，粘贴与 manifest.json 的 sha256 核对摘要（rules/ 须逐字节不变）；涉及 tools/ 改动时说明脱敏口径，否则写 N/A -->

## AI 辅助声明

<!-- 是否使用 AI 辅助生成或修改本 PR 内容？参与了哪些部分、如何人工核对？ -->
