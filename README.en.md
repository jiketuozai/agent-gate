# Generic Git Pre-Receive Governance Gate (Open-Core Engine Layer)

A fail-closed collaboration governance layer built on a Git server-side `pre-receive` hook and an `OWNERS` longest-prefix write-permission matrix, bundled with a policy/rules generator, a local pre-push shadow checker (`check`), a commit replay tool, and end-to-end smoke scripts.

This tree is the clean open-core staging of the upstream governance repository's engine layer: rules, an environment-neutralized derivative of the hook, five companion scripts, and desensitized documentation.

## Scope: What Is Included vs. Excluded

**Included (this directory):**
- `rules/`: pre-generated generic rules bundle (10 files: `OWNERS`, `README.md`, `manifest.json`, the environment-neutralized `ops/hooks/pre-receive-gate.sh`, and six policy files under `ops/hooks/policy/`).
- `tools/`: five scripts (`check.py`, `replay.py`, `gen_rules.py`, `smoke-gate.sh`, `smoke-generic.sh`) plus one unit test file (`test_check_v02.py`, 7 test cases).
- `docs/`: desensitized specification, baseline snapshot, and stage verification reports (currently Chinese-only).

**Excluded (not open-sourced here):**
- Gitea hosting setup, the merge-service daemon, the HTTP event bus, dashboards, review scheduling, and cron jobs.
- Private project data, session ledgers, host/seat topology, real accounts, tokens, and credentials.
- The upstream, non-neutralized source `ops/` tree. `rules/` is a generated derivative, never hand-copied.

## Core Principles

1. **Server-side hook is the sole authority**: `pre-receive` is the only enforcement point. `tools/check.py` is a read-only local shadow check and never replaces the hook.
2. **Fail-closed**: paths not matched by `OWNERS` are rejected; missing or malformed policy files are rejected; the generator aborts with exit code 2 and writes nothing if its desensitization self-check finds residual source identifiers.
3. **Identity and permissions**: the pusher identity is injected by the server (for example Gitea's `GITEA_PUSHER_NAME`) and mapped through `identities.txt` / `actors.txt`. `OWNERS` grants rights by longest prefix across tiers such as `rule`, `human`, `self`, `review`, `merge`, `any`, `ledger`, `project`, and `registry`.
4. **Only intended rule difference in the derived gate**: the derived `pre-receive-gate.sh` generalizes the project `workspace:` pointer check from a fixed private address to any `<host>` (`\\<host>\ws\projects\<slug>` or `/workspace/projects/<slug>`). All other ownership, append-only, ledger, registry, and merge-protection rules are unchanged (see `docs/spec.md` and `docs/step5-report.md`).
5. **Event reporting disabled by default**: the derived gate sends no HTTP events unless `GATE_AB_URL` is non-empty (default: empty). Other optional environment variables are `GATE_AB_TOKEN_FILE`, `GATE_REJECT_LOG`, and `GATE_MACHINE`.

## Path Conventions and Usage (Read First)

The five scripts in `tools/` and `test_check_v02.py` have been **scrubbed for public naming** before release: internal host, identity/login, model, and product literals were replaced with generic placeholders (`agent-N`, `agent-N-login`, `merge-login`, `GATE_*` env prefix, etc.), so they are **not byte-identical** to upstream `tools/`. Only `rules/` (10 files) remains a byte-identical, untouched copy of the upstream pre-generated rules bundle. Default relative paths inside the scripts still assume the upstream layout:

| Script | Purpose | Input paths and usage | Exit codes | External availability |
|---|---|---|---|---|
| `tools/gen_rules.py` | Derives generic rules from source policy files (placeholder identities/logins, sample project list, generic `GATE_*` env normalization, leak self-check) | Needs a **source repository root** containing `OWNERS` and `ops/hooks/...`: `python tools/gen_rules.py --repo <source-repo-root> [--out <out-dir>] [--config <scrub-config.json>] [--check]`. Default output is `<source-repo-root>/20-projects/v2-portable/dist/generic-rules`. Source-specific literal patches and internal model names are supplied via `--config` JSON (`gate_patches`, `policy_patches`, `review_model_tokens`, `extra_replacements`, etc.); `rules/` is the upstream pre-generated bundle, not generated on the fly here. | `0` OK/consistent; `1` drift under `--check`; `2` bad input or self-check failure (nothing written) | Usable externally (requires source `OWNERS`/`ops` layout in the target source repo; source-specific scrub rules go in your own `--config`) |
| `tools/check.py` | Local shadow check: branch naming, `OWNERS`, append-only, size/conflict lint, ledger, registry, merge-tree recomputation, secret patterns | `python tools/check.py --repo <git-repo> --commit <sha> --actor <login> [--branch <branch>]` or `--range <base>..<head>` | `0` PASS (WARN allowed); `1` FAIL; `2` bad arguments/repo read error | Directly usable externally (point `--repo` at any target git repository) |
| `tools/replay.py` | Replays `check.py` verdicts over historical non-merge commits and compares with whether they landed on main | `python tools/replay.py --repo <git-repo> [--limit 30] [--out <report>]` (default `IDENTITIES` uses generic placeholder logins; adapt to your identities) | `0` completed (inspect the printed summary) | Directly usable externally (point `--repo` at a git repository) |
| `tools/smoke-generic.sh` | Runs the derived gate in a temporary bare repo: 16 pass/reject scenarios + 1 fake-curl reporting control (17 assertions total) | Reads the derived bundle from `<repo-root>/20-projects/v2-portable/dist/generic-rules/`: `bash tools/smoke-generic.sh [repo-root]` (default root: three levels above the script) | `0` all pass (`PASS=17 FAIL=0`); `1` mismatch; `2` environment/setup failure | Directly usable externally (assemble this repo's `rules/` and `tools/` in the staging layout below) |
| `tools/smoke-gate.sh` | Reference script: runs 15 pass/reject scenarios against a non-neutralized source gate in a temporary bare repo | Reads `OWNERS`, `ops/hooks/pre-receive-gate.sh`, and `ops/hooks/policy/*.txt` from `<repo-root>`: `bash tools/smoke-gate.sh [repo-root]`. Built-in fixtures use generic placeholder identities and sample projects (`agent-1..3`, `20-projects/example`, `20-projects/other`); adjust them to your policy before running | `0` all pass (`PASS=15 FAIL=0`); `1` mismatch; `2` environment/setup failure | Reference use (requires source tree layout and fixtures matching your `identities.txt`/`actors.txt`/`projects.txt`) |

### Smoke-Testing `rules/` Directly from This Layout

Without editing the scripts, assemble copies of this repo's `rules/` and `tools/` in a temporary directory in the upstream relative layout:

```bash
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/20-projects/v2-portable/dist"
cp -r rules "$STAGE/20-projects/v2-portable/dist/generic-rules"
cp -r tools "$STAGE/20-projects/v2-portable/tools"

bash "$STAGE/20-projects/v2-portable/tools/smoke-generic.sh" "$STAGE"
# Expected last line: smoke-generic: PASS=17 FAIL=0 ..., exit code 0
rm -rf "$STAGE"
```

### Running `test_check_v02.py` in the Staging Layout

The policy self-check in `test_check_v02.py` resolves the repository root three levels above the test file and validates `OWNERS` plus `ops/hooks/policy/*` on `origin/main` (or `HEAD`), so the staging root needs a temporary git commit seeded with the policy files from `rules/`:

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
# Expected: Ran 7 tests ... OK, exit code 0
rm -rf "$STAGE"
```

See `CONTRIBUTING.md` for contribution rules and `SECURITY.md` for private vulnerability reporting.

Runtime requirements: Linux or Windows Git Bash (bash 5+, git 2.38+ for `git merge-tree --write-tree`). Python scripts use only the standard library (Python 3).

## Deployment Notes

1. Install `OWNERS` and `ops/hooks/policy/*` before enabling the hook so fail-closed policy checks do not lock you out.
2. Bootstrap `main` with an initial push before installing the hook; then copy the derived gate to `hooks/pre-receive` in the bare server repository and make it executable.
3. Identities in `rules/` (`agent-1..`, `agent-N-login`) and the sample project (`20-projects/example`) are placeholders. Replace them via your own source rules and regenerate (or adapt in your deployment tree) before production use, then run `smoke-generic.sh`.
4. `GATE_REJECT_LOG` defaults to `/var/log/pre-receive-gate/reject.log`. Create that directory or set the variable explicitly if you want reject logs persisted.

## Related projects

These projects work in adjacent areas — Git supply-chain authentication, agent responsibility charters, local agent sandboxing, and agent governance planes — with different emphases:

| Project | Focus | How this project differs |
|---|---|---|
| [gittuf](https://github.com/gittuf/gittuf) | Protects Git refs and supply-chain integrity with signed namespace policies | Focuses on cryptographic signatures and ref authorization; this project enforces path-level write rights at push time instead of replacing signing |
| [sequoia-git](https://gitlab.com/sequoia-pgp/sequoia-git) | Policy language and commit authentication based on OpenPGP certificates (`sq-git`) | Centers on commit signature certificates and policy files; this project centers on server-side pusher mapping and directory-level permissions |
| [agenraci](https://github.com/jing-ny/agenraci) | Machine-checkable RACI charter format and linter for human/AI teams | Statically checks role consistency in charter files; does not intercept `git push` itself |
| [OpenGantry](https://github.com/jeger-ai/opengantry) | Local execution boundaries, workspace protection, and pre-merge verification CLI for coding agents | Focuses on isolating a single agent session and checking its plan; this project focuses on server-enforced write permissions for shared multi-identity repos |
| [bernstein](https://github.com/sipyourdrink-ltd/bernstein) | Agent governance plane with policy as code, deterministic scheduling, and hash-chain audit | Governs agent scheduling and audit chains rather than enforcing git `pre-receive` hooks |
| [hive](https://github.com/hivecommons/hive) | Work-governance plane and ACMM permission matrix built on GitHub Apps / rulesets | Targets hosted GitHub via Apps / rulesets; this project targets self-hosted Gitea server-side hooks |

This project's distinctive combination: **self-hosted Gitea `pre-receive` as the sole enforcement point** (fail-closed; local `check.py` is only an advisory shadow check) + **`OWNERS` longest-prefix write permissions** (multi-tier, path-granular authorization, deny by default) + **pusher identity injection by the server** (the Gitea pusher login is mapped to an internal identity, never trusting client-claimed identity) + **heterogeneous-source reviewer** (reviews run on a model/backend from a different source than the writer, with model, backend, and verdict fields recorded in the review report).

Note: all files under `docs/` are currently written in Chinese only.

## License

Apache License 2.0. Copyright: `Copyright 2026 jiketuozai`. See `LICENSE`.

Chinese version: see `README.md`.
