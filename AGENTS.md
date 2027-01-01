# Repository Guidelines

## Agent skills

### Issue tracker

GitHub Issues on `ACautomata/Microscopium`. See `docs/agents/issue-tracker.md`.

### Triage labels

See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` at root, ADRs in `docs/adr/`). See `docs/agents/domain.md`.

## Development workflow

Git Flow + Conventional Commits、Python OOP 静态检查、auto mode 权限规则和 PR AI 审查均由 **Sagittarius** 插件（`sagittarius@sagittarius`）提供，规则以插件内置配置为准（见 `/sagittarius:gitflow` skill）。仓库不再保存 `gitflow.toml`、`python-rules.toml`、`auto-mode.toml`、`.githooks/` 或 Ordo 自举/审查脚本。

- 本地分支创建、提交、推送、合并由 Sagittarius 的 PreToolUse hooks 约束；手动检查用 `/sagittarius:lint`。
- 短期分支（`feature/*`、`release/*`、`hotfix/*`）只由生命周期自动化在关联 issue 关闭且无 open PR 后删除；禁止 `--delete-branch`、`git push --delete` 或网页/API 手动删除。
- 合并方式：`feature/*`、`release/*`、`hotfix/*` 用 squash；`main` → `develop` 同步 PR 用 merge commit。
- 仓库级权限规则（`autoMode` / `permissions.deny`）由用户显式运行 `/sagittarius:sync` 同步到用户级 `~/.claude/settings.json`。
- 测试通过根目录 `Makefile` 运行：`make test` 或 `make check`（即 CI 的 `CI` workflow 所运行的检查）；Lean 多版本审计兼容测试用 `make test-lean-compat LEAN_VERSION=<版本>`。
