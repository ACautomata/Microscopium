## Agent skills

### Issue tracker

Issues live in GitHub Issues on `ACautomata/Microscopium`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` at root, ADRs in `docs/adr/`). See `docs/agents/domain.md`.

## Development workflow

Git Flow + Conventional Commits. Rules live in `gitflow.toml`; details in `docs/agents/git-flow.md`.

- Branches: `feature/<kebab-case>` and `release/<x.y.z>` branch from `develop`; `hotfix/<x.y.z>` branches from `main`. Never commit directly to `main` or `develop`.
- Merge `feature/*` back into `develop`; merge `release/*` into `main` (tag it) then back into `develop`; merge `hotfix/*` into `main` (tag it) then back into `develop`.
- PR targets: `feature/*` → `develop`; `release/*` and `hotfix/*` → `main`.
- Commits: Conventional Commits `<type>(<scope>): <summary>` (types: feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert).
- Lint: enable hooks once per clone with `git config core.hooksPath .githooks`; full check is `python3 scripts/lint_git.py check`. CI runs the same rules on every PR.
