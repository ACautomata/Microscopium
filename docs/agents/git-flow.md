# Git Flow 开发流程

分支模型、提交规范与 PR 规则以 `gitflow.toml` 为准，由 `scripts/lint_git.py` 执行（`--help` 列出全部子命令）。

## 合并流程

| 分支 | 从哪来 | 合并到 | 用途 |
| --- | --- | --- | --- |
| `main` | — | — | 生产分支，只接收 `release/*`、`hotfix/*` 的合并并打 tag |
| `develop` | `main`（初始化） | — | 集成分支，只接收 `feature/*`、`release/*`、`hotfix/*` 的合并 |
| `feature/*` | `develop` | `develop` | 新功能 |
| `release/*` | `develop` | `main`（打 tag）然后回合并到 `develop` | 发布准备 |
| `hotfix/*` | `main` | `main`（打 tag）然后回合并到 `develop` | 生产紧急修复 |
| `support/*` | `main` | 不合并 | 旧大版本维护 |

- 合并一律使用 `--no-ff`。
- `main`、`develop` 是受保护分支，只通过合并推进。
- PR 合入 `develop` 后，`close-linked-issues` 工作流会关闭描述里用关闭关键字（如 `Closes #12`）引用的 issue；GitHub 只在合入默认分支时自动关闭。

## 本地启用

`.githooks/` 里的 hooks 默认不生效，每个 clone 启用一次：

```sh
git config core.hooksPath .githooks
```

## AI 检查

`ai-review.yml` 在每个 PR 提交（`opened`、`reopened`、`ready_for_review`、`synchronize`）时触发两阶段审查：

1. PR-Agent（`the-pr-agent/pr-agent`）用 `anthropic/glm-5.4` 快速审查并发评论。
2. 仅当本次提交让 PR-Agent 从「有问题」转为「没有问题」（`key_issues_to_review` 为空且 `security_concerns` 为 `No`）时，Claude Code Action（`ACautomata/claude-code-action`）用 `glm-5.4[1m]` 做深入审查。上一次结果记录在 PR 标签 `pr-agent:clean` 上，标签存在时后续保持无问题的提交不再触发。

两者都走 `ANTHROPIC_BASE_URL=https://open.bigmodel.cn/api/anthropic`，需要仓库 secret `ANTHROPIC_API_KEY`。

## 修改规则

改 `gitflow.toml` 即可，linter、hooks 与 CI 都读取同一份文件。
