# Microscopium

`microscopium`：通过 `@check` 装饰器把 Python 函数链接到手写规格，运行 TLC 模型检验或 Lean 4 证明检查的库。领域术语见 [`GLOSSARY.md`](GLOSSARY.md)，设计决策见 [`docs/adr/`](docs/adr/)。

## 局限：通过检查意味着什么？

**检查只针对手写模型或证明。绑定只声明对应关系，无法证明 Python 函数符合规格。**
即使函数改错了，只要模型没变，检查仍可能通过。装饰器原样返回函数，不记录调用轨迹，
也不从代码生成规格或从函数签名推导配置常量。请另写 Python 测试来覆盖实现。

## 安装

Lean 4 用户请参阅 [Lake 项目和 Mathlib 使用说明](#在-lake-项目中检查-lean-4-证明)。
模块绑定、测试证据、严格覆盖与差异比较见 [Lake 完整示例](examples/lake/README.md)。

在仓库根目录、Python 3.11+ 虚拟环境中任选一条命令。核心库没有第三方运行时依赖。

```sh
python -m pip install .
python -m pip install '.[pytest]'  # 同时安装 pytest，自动注册插件
```

运行 TLC 需要能在 PATH 上找到 `java`。首次使用会下载固定版本的
`tla2tools.jar` 并校验 SHA-256。离线时可设置 `TLACHECK_JAR` 指向可信的本地
jar（跳过下载和校验）。工具链不可用时，结果会给出下载地址与放置路径。

## 快速上手

在新目录中放入 [Tiny.tla](tests/fixtures/Tiny.tla)、
[pass.cfg](tests/fixtures/pass.cfg) 和 [violation.cfg](tests/fixtures/violation.cfg)，
再创建 `test_toggle.py`：

```python
from microscopium import TLA, check

@check(TLA("Tiny.tla", config="pass.cfg", operator="Next"))
def advance(x):
    return 1 - x
```

模型让 `x` 从 0 开始在 0 和 1 之间切换。`pass.cfg` 检查 `x <= 1`，
应得到 `PASSED`。换成 `violation.cfg` 检查 `x = 0`，应得到 `VIOLATED`
和反例 `x = 0 → x = 1`。`operator` 仅用于显示和轻量的定义存在性检查，
不会传给 TLC。实际检验哪些性质由 `.cfg` 决定。

### CLI 和 pytest

```sh
microscopium list test_toggle.py
microscopium run test_toggle.py
microscopium run --json --no-cache test_toggle.py
python -m pytest --microscopium -v test_toggle.py
```

**扫描会导入模块并执行顶层代码。** 只指定可信且可安全导入的目标。
`list` 和 `run` 都接受模块名、包名、文件或目录，省略目标会扫描当前目录。
用可重复的 `--exclude` 排除相对路径或路径组件，例如
`microscopium list --exclude '.venv' --exclude 'scripts' .`。

`run` 退出码为 0（全部通过或没有绑定）、1（存在违反、未证明、错误或超时）、
2（用法或收集错误）、3（有工具链不可用且没有退出码 1 的失败）。
`--json` 输出可用 `SuiteResult.from_json` 读取。

pytest 仅在加了 `--microscopium` 时为已收集的测试模块中定义的绑定生成测试项，
不会额外扫描源码目录。每条绑定对应一个测试项，非 `PASSED` 即失败，
报告会展示反例或失败详情。仅导入其他模块的函数不会为它生成测试项。
Lean 模块绑定可用 `python -m pytest --microscopium --microscopium-project demo=/absolute/root`
指定项目根目录。多个项目可重复使用该选项。

要同时检查 Lean 证明，在同一目录创建 `Tiny.lean`：

```lean
theorem Tiny.advance : 1 - 0 = 1 := by decide
```

将 `test_toggle.py` 改成：

```python
from microscopium import Lean, TLA, check

@check(TLA("Tiny.tla", config="pass.cfg", operator="Next"))
@check(Lean("Tiny.lean", theorem="Tiny.advance"))
def advance(x):
    return 1 - x
```

安装 Lean 4 后运行 `python -m pytest --microscopium -v test_toggle.py`。
`test_lean` 和 `test_tla` 分别标明定理名和配置文件。把 `by decide` 改为
`by sorry`，Lean 项会报告 `UNPROVEN` 和 `sorryAx`，TLC 项仍会执行。

### Python API

在示例目录中运行：

```python
from test_toggle import advance
from microscopium import CheckRunner, SpecRegistry, Verdict

suite = CheckRunner().verify(advance, timeout=30)
for binding, result in suite.entries:
    print(binding.language, result.verdict)
    assert result.verdict == Verdict.PASSED, result.reason or result.raw_output

registry = SpecRegistry()
registry.collect(advance)
for binding, outcome in registry.run_all(force=True).entries:
    print(binding.function, outcome.verdict, outcome.trace)

def unbound():
    pass

try:
    CheckRunner().verify(unbound)
except ValueError as error:
    print(error)  # unbound has no @check bindings
```

- `@check(TLA())` 默认使用函数源文件旁的 `specs/<函数名>.tla`、规格同目录同名的
  `.cfg` 和原样函数名作为 operator。显式相对路径均相对于函数所在目录。
  用于方法时，将 `@check` 写在最靠近 `def` 的位置。
- `verify(函数)` 按装饰器从内到外的顺序执行全部绑定，返回 `SuiteResult`。
  函数没有绑定时抛出 `ValueError`。批量入口 `verify_all([])` 仍返回空套件，
  CLI 筛选无匹配项时报告 `0 bindings` 并以状态码 0 退出。
  `verify(registry.bindings[0])` 仅执行选中的绑定，返回 `CheckResult`。
  收集器也接受类、模块、包和目录。同一绑定重复收集时只保留一次，
  分别声明的绑定即使参数相同也会保留。`run_all()` 逐条执行，失败后继续。
- TLA+ 绑定默认限时 300 秒，Lean 绑定默认不限时。`verify` 和 `run_all` 的
  `timeout` 对每条绑定单独生效，与绑定时限取较小值。`None` 表示该层不设限。
  Lean 的时限包含工具探测、构建、编译和审计。

## 在 Lake 项目中检查 Lean 4 证明

将 Lean 文件放在 Lake 已声明的库或可执行目标中。比如在已有 Mathlib 依赖的项目里，
若库名为 `Demo`，可在 `Demo/Proof.lean` 中写入：

```lean
import Mathlib

theorem add_zero_example (n : ℕ) : n + 0 = n := by simp
```

在项目根目录的 Python 文件里声明绑定：

```python
from microscopium import Lean, check

@check(Lean("Demo/Proof.lean", project_root="."))
def add_zero(n):
    return n + 0
```

两个相对路径均以声明绑定的 Python 文件为基准。省略 `project_root` 时，从 Lean 文件所在目录向上
查找最近的 `lakefile.toml` 或 `lakefile.lean`。只有找不到项目时才按独立文件检查。
显式根目录必须包含 Lake 配置及目标文件。配置错误、无法识别模块或构建失败均会报告错误。

请确保 PATH 中有 `lean` 和 `lake`，推荐通过 Elan 和项目的 `lean-toolchain` 固定版本。
`Audit.lean` 需要 Lean 4.27.0 起提供的 `ModuleSetup.package?`。兼容性测试覆盖
4.26.0 的不兼容诊断，以及 4.27.0、4.32.0、4.33.0 和 4.37.1 的独立文件及 Lake 审计。
其他版本可将对应工具链放在 PATH 首位，运行 `make test-lean-compat LEAN_VERSION=4.36.0`
（替换为实际版本）。审计失败时请查看 `reason`、`lean_version` 和原始编译输出。

执行检查时在项目根目录探测 Lean 版本，用 Lake 准备所需依赖、按项目参数编译目标，
并在 Lake 环境中审计本次编译生成的模块。可复用 Lake 增量构建产物。每次执行都重新检查证明。
绑定的 `timeout` 与调用方时限取较短值，覆盖探测到审计的全过程。首次构建 Mathlib 可能较慢，
可先按项目说明准备构建缓存。

仅检查可信项目。Lake 配置、依赖及 Lean 代码可能在本机执行，Microscopium 不提供沙箱，
不主动安装工具链或升级依赖。Elan 和 Lake 自身可能联网下载工具链、依赖或构建产物。
检查通过仅适用于手写规格，不能证明 Python 实现与之相符。

## 缓存与复查

TLC 工具链和结果默认保存在 `~/.cache/tlacheck/`，可用 `TLACHECK_CACHE_DIR` 更改。
仅 TLC 使用结果缓存，依据规格与配置内容、全部 `CheckOptions`、工具版本和覆盖 jar 的内容。
TLC 返回的 `PASSED`、`VIOLATED` 和 `ERROR` 可被复用；超时、工具链不可用
和前置检查失败不会写入缓存。

Lean 每次都重新审计证明。Lake 可复用依赖的构建产物，`--no-cache` 和 `force=True` 不影响 Lake。

**外部依赖可能使缓存过期。** 被引用的其他 TLA+ 模块、外部数据和超时上限
不参与缓存键。依赖变化后可用 `--no-cache` 或 `force=True` 跳过读写；
这不会清掉旧结果，后续运行可改用新的缓存目录。

## 维护者测试

在已激活的虚拟环境和仓库根目录中运行：

```sh
python -m pip install -e '.[pytest]'
make check
MICROSCOPIUM_INTEGRATION=1 make check
```

最后一条命令会使用真实 TLC，覆盖 API、安装后的 CLI 和 pytest 插件自动发现。
缺少 Java 或无法取得 jar 时跳过真实 TLC 测试。

## 仓库协作

本仓库的协作工具链整合自模板仓库 [ACautomata/Ordo](https://github.com/ACautomata/Ordo)：基于 GitHub Issues、Matt Pocock 工程技能（`mattpocock-skills`）与 pstack 组织协作，内置 Git Flow + Conventional Commits 分支/提交规范、确定性 Python OOP 检查、两阶段 AI 代码审查，以及首次启动即自动补齐分支、rulesets、triage 标签、Actions secrets 与 Claude 插件的自举机制。

## 内容

| 路径 | 作用 |
| --- | --- |
| `AGENTS.md` | 唯一仓库入口（不另建 `CLAUDE.md`，Claude Code 原生读取 `AGENTS.md`），避免 `setup-matt-pocock-skills` 把 `## Agent skills` 写进两个文件 |
| `docs/agents/` | `issue-tracker.md`、`triage-labels.md`、`domain.md` 与 `setup-matt-pocock-skills` 种子一致；另有 `git-flow.md`、`auto-mode.md` |
| `.claude/settings.json` | 声明 `mattpocock` / `cursor-plugins` 插件市场，启用 `mattpocock-skills` 与 `pstack`，注册 `SessionStart` 自举与 review autofix hook |
| `.claude/rules/pstack-models.md` | 项目级 pstack 模型规则（Claude Code 自动加载，格式同 `setup-pstack`） |
| `.claude/hooks/` | `bootstrap.sh`（首次启动幂等自举）与 `review-autofix-*.sh`（监听 PR 的 AI 审查结果、返回给会话并在停止前提醒未处理项） |
| `GLOSSARY.md` | 领域术语文档（符合 `domain-modeling` 的 `GLOSSARY-FORMAT.md`）；ADR 按需懒创建于 `docs/adr/0001-<slug>.md` |
| `gitflow.toml` | Git Flow 与 Conventional Commits 规则的唯一来源 |
| `python-rules.toml` | Python OOP/组合规则的确定性检查配置（属性上限、允许的第三方基类等）及覆盖范围注释 |
| `auto-mode.toml` | `~/.claude/rules/` 中未被确定性检查覆盖、且无法确定性化的判断性规则的 auto mode soft deny 源文件（由自举合并进 `~/.claude/settings.json`，见 `docs/agents/auto-mode.md`） |
| `Makefile` | 任务运行器：`make help` 列出全部任务（hooks、lint、test、bootstrap、issue 分支生命周期、AI 审查）；目标只调用 `.github/` 与 `.githooks/lib/` 中的代码 |
| `.githooks/` | `lib/lint_git.py`（分支/提交/PR 校验）、`lib/lint_python.py`（Python OOP 规则的 AST 确定性检查）与 `pre-commit`、`commit-msg`、`pre-push` 钩子（只调用 `make` 目标） |
| `.github/` | `bootstrap_repo.py`、`branch_lifecycle.py`、`ai_review.py`、`review_autofix.py` 与 `review/`：仓库自举、短期分支回收、AI 审查范围与发布、review autofix 监听逻辑（无 `scripts/` 目录） |
| `REVIEW.md` | PR-Agent 和 Claude Code 共用的审查策略 |
| `.github/workflows/` | `git-flow lint`、`issue branch lifecycle` 与 `AI review` |
| `.github/rulesets/` | GitHub 分支 ruleset 定义（保护 `main`/`develop`、限制分支创建名） |

## 初始化

1. 本机准备好前置条件：
   - `gh auth login`（有本仓库 admin 权限）；
   - AI 审查用的 API key 通过仓库 Actions secret `ANTHROPIC_API_KEY` 提供；需要在本地重新设置时写入 gitignored 的 `.env`（`echo 'ANTHROPIC_API_KEY=<你的 BigModel key>' > .env`）或 `export ANTHROPIC_API_KEY=...`；若当前 `gh` 登录 token 权限不足（rulesets、标签或 Actions secrets），可在 `.env` 中另配 `GH_ADMIN_TOKEN`（同时需要 Administration、Secrets、Issues 的读写权限）。
   - 若仓库为**私有**且个人账号是 **GitHub Free**，GitHub 不会启用私有仓库的 rulesets（需 GitHub Pro 或把仓库设为公开）。
2. 在仓库目录启动 Claude Code 并接受工作区信任提示：
   - `SessionStart` 会自动通过 `make bootstrap-auto` 运行仓库自举（`.github/bootstrap_repo.py --auto`，幂等），完成本地 hooks、`develop` 分支、关闭“合并后自动删分支”（交给 issue 生命周期）、triage 标签、rulesets、`ANTHROPIC_API_KEY` secret、auto mode soft deny 同步，以及 `mattpocock-skills`、`pstack` 插件安装。
   - 若插件是在本次会话中途安装的，执行 `/reload-plugins` 或重开会话即可加载 `/mattpocock-skills:*` 与 `/pstack:*`。
   - 不启动 Claude Code 时，也可直接运行 `make bootstrap`；预览动作用 `make bootstrap-dry-run`。

所有任务通过根目录 `Makefile` 运行（`make help`），不再使用 `scripts/` 目录。可运行 `/mattpocock-skills:setup-matt-pocock-skills` 和 `/pstack:setup-pstack` 复核/定制配置。

## AI 检查

配置仓库 Actions secret `ANTHROPIC_API_KEY` 后，PR-Agent 先快审并更新 PR 描述，快审没有阻塞问题时再由 Claude Code Action 深审。两者共用一条持续更新的 PR 评论。前两轮审查完整 PR，第三轮起只审增量。第三轮或之后仍有阻塞问题时，工作流会暂停并请作者重新考虑方案。调整后，作者或维护者可评论 `/review restart` 重新开始。

会话中创建 PR 时，review autofix hooks 会专门监听该 PR，阻塞等待 AI 审查结果并返回给会话，由 hook 消息直接给出处理规则；状态持久化，Claude Code 重启后自动恢复。详见 [Review autofix](docs/agents/git-flow.md#review-autofix)。

## 校验规则

- 分支：`main`、`develop`（受保护）、`feature/<kebab-case>`、`release/<x.y.z>`、`hotfix/<x.y.z>`、`support/<major>.x`。
- 提交：Conventional Commits `<type>(<scope>): <summary>`。
- PR：head → base 符合 Git Flow，描述必须链接至少一个 issue（如 `Closes #12`）；`release/*`、`hotfix/*` squash 合入 `main` 后通过 `main` → `develop` 的 merge commit 同步 PR 回合。
- 短期分支删除：`feature/*`、`release/*`、`hotfix/*` 禁止手动删除（本地 `pre-push` 拦截，合并 PR 不加 `--delete-branch`；网页/API 误删且关联 issue 未关闭时由看门狗自动恢复），统一由 `issue-branch-lifecycle.yml` 在关联 issue 全部关闭且分支无 open PR 后自动删除；issue 本身只关闭不物理删除。详见 `docs/agents/git-flow.md`。

## Python 提交前确定性检查

`.githooks/lib/lint_python.py` 用纯 `ast` 对 Python OOP/组合规则做确定性检查（零第三方依赖），在 `pre-commit`（检查 git 暂存区中的 `.py` 文件）和 CI（检查全部 `.py` 文件）强制执行：

- 禁止模块级自由函数（`main` 除外）及模块级赋值 lambda（`PY101`）。
- 禁止继承具体实现类；只允许 `Protocol`/`ABC` 接口（含跨文件定义的接口）、异常类、`NamedTuple`/`TypedDict`/`Enum` 及 `python-rules.toml` 里 `allowed_bases` 配置的框架基类（`PY201`）。
- 普通类最多 10 个实例属性（`dataclass` 等纯数据类豁免），禁止用 `self.context/state/data/options` 存非结构化 `dict` 绕过（`PY301`/`PY302`）。
- 禁止 `Helper`/`Utils`/`Common` 等泛化类名、下划线开头的私有类名、嵌套/函数内类、纯静态方法工具类（`PY401`–`PY403`）。
- 禁止目录/包名含下划线（`PY501`）；禁止相对 import、`try` 块内 import、函数或类体内 import（`PY601`–`PY603`）。

哪些属于确定性覆盖、哪些仍需人工评审（如“职责是否单一”“调用方是否依赖接口类型”），已在 `python-rules.toml` 头部注释中逐条写明。手动运行：`make lint-python` 或 `make lint-python-staged`。

无法确定性化的判断性规则由 auto mode soft deny 在工具调用时软约束，见 `docs/agents/auto-mode.md`。
