# Git Flow 开发流程

本仓库采用 Git Flow 分支模型与 Conventional Commits 提交规范。规则的唯一来源是仓库根目录的 `gitflow.toml`，由 `scripts/lint_git.py` 执行。

## 分支模型

| 分支 | 从哪来 | 合并到 | 命名 | 用途 |
| --- | --- | --- | --- | --- |
| `main` | — | — | `main` | 生产分支：只接收 `release/*`、`hotfix/*` 的合并并打 tag。**受保护** |
| `develop` | `main`（初始化） | — | `develop` | 集成分支：只接收 `feature/*`、`release/*`、`hotfix/*` 的合并。**受保护** |
| `feature/*` | `develop` | `develop`（`--no-ff`） | `feature/<kebab-case>`，如 `feature/add-result-cache` | 新功能 |
| `release/*` | `develop` | `main`（`--no-ff`，打 tag）然后回合并到 `develop` | `release/<major>.<minor>.<patch>`，如 `release/0.2.0` | 发布准备 |
| `hotfix/*` | `main` | `main`（`--no-ff`，打 tag）然后回合并到 `develop` | `hotfix/<major>.<minor>.<patch>`，如 `hotfix/0.2.1` | 生产紧急修复 |
| `support/*` | `main` | 不合并 | `support/<major>.x`，如 `support/0.x` | 旧大版本维护 |

- 永远不要直接向 `main` 或 `develop` 提交；pre-commit hook 会拒绝。
- PR 目标分支：`feature/*` → `develop`；`release/*`、`hotfix/*` → `main`。
- 分支名总长不超过 72 个字符；`feature` 名称只允许小写字母、数字和连字符。

## 提交信息

格式为 Conventional Commits 1.0.0：`<type>(<scope>): <description>`。

- `type` 必填，取值：`feat`、`fix`、`docs`、`style`、`refactor`、`perf`、`test`、`build`、`ci`、`chore`、`revert`。
- `scope` 可选，放在圆括号中，小写字母、数字及 `. _ / -`。
- 破坏性变更在 type 后加 `!`（如 `feat!: ...`），或在 footer 写 `BREAKING CHANGE:`。
- 标题最长 100 个字符，不以句号结尾；正文与标题之间空一行。
- 自动生成的合并提交（`Merge branch ...`）与 `Revert "..."` 提交放行。

示例：

```
feat(cache): add content-addressed check result cache
fix(tlc): report UNAVAILABLE when java is missing
docs(adr): record TLC-only backend decision
```

## Lint

规则集：`gitflow.toml`。执行器：`scripts/lint_git.py`（仅依赖 Python 3.11+ 标准库）。

| 命令 | 检查内容 |
| --- | --- |
| `python3 scripts/lint_git.py branch [NAME]` | 分支名是否符合 Git Flow；受保护分支默认被拒 |
| `python3 scripts/lint_git.py target HEAD BASE` | PR 的 head 分支是否允许合并到 base |
| `python3 scripts/lint_git.py base` | 当前分支是否基于其规定的来源分支，且领先于它 |
| `python3 scripts/lint_git.py commits [RANGE]` | 提交信息是否符合 Conventional Commits |
| `python3 scripts/lint_git.py message FILE` | 校验单个提交信息文件（commit-msg hook 使用） |
| `python3 scripts/lint_git.py check` | 对当前分支执行 branch + base + commits 全套检查 |
| `python3 scripts/lint_git.py pull-request HEAD BASE` | CI 使用的完整 PR 检查 |

Git hooks 放在 `.githooks/`，每个 clone 启用一次：

```sh
git config core.hooksPath .githooks
```

- `pre-commit`：拒绝在 `main`/`develop` 上提交，拒绝不合规分支名。
- `commit-msg`：拒绝不合规提交信息。
- `pre-push`：运行 `check`，阻止不合规分支推送。

CI：`.github/workflows/git-flow-lint.yml` 在指向 `main` 或 `develop` 的 PR 上运行 `pull-request` 检查（分支名、PR 目标分支、提交信息）。

## 修改规则

改 `gitflow.toml` 即可，linter、hooks 与 CI 都读取同一份文件；同步更新本文件说明。
