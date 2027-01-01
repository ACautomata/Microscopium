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

`make check` 运行单元测试（与 `.github/workflows/ci.yml` 一致）；Git Flow 与 Python OOP 规则检查由 Sagittarius 插件负责（`/sagittarius:lint`）。

## 仓库协作

本仓库与 Git Flow 规范、Conventional Commits、Python OOP 静态检查、auto mode 权限规则、短期分支生命周期和 PR AI 审查重合的仓库内工具链已全部移除，统一改由已安装的 **Sagittarius** Claude Code 插件（`sagittarius@sagittarius`）提供：

- **本地规则与门禁**：Sagittarius 的 SessionStart / PreToolUse / PostToolUse hooks 直接生效，规则只读取插件内置的 `config/gitflow.toml` 与 `config/python-rules.toml`，不读取仓库根目录的规则文件，也不写入仓库 `.claude/settings.json` 或 `.githooks/`。
- **云端 CI 与分支回收**：以下文件是 Sagittarius `init` 部署的原样资产，请勿手工编辑（升级或补齐时运行 `/sagittarius:init`）：
  - `.github/workflows/git-flow-lint.yml`（提供必需的 `git-flow` PR 检查）
  - `.github/workflows/issue-branch-lifecycle.yml`
  - `.github/workflows/claude-review.yml`（只读 AI Reviewer；需你在 GitHub 仓库 Settings → Secrets and variables → Actions 自行配置 `ANTHROPIC_API_KEY` 后才会启用模型调用）
  - `.github/sagittarius/`（`flowrules.py`、`lifecycle.py`、`lifecycle_core.py`、`pr_lint.py`、`gitflow.toml`）
- **分支与权限规则入口**：
  - `/sagittarius:gitflow`：查看 Git Flow、Conventional Commits、worktree 分支映射与 review 循环规则。
  - `/sagittarius:lint`：手动运行 Python OOP 与 Git Flow 检查。
  - `/sagittarius:doctor`：只读诊断权限规则同步状态、Git Flow 与 AI review 就绪状态。
  - `/sagittarius:sync`（仅用户本人显式调用）：把插件的 7 条 `soft_deny`、1 条 `hard_deny` 和 13 条 `permissions.deny` 同步到用户级 `~/.claude/settings.json`，并清理早期 Ordo 遗留的旧 soft deny 条目。
  - PR AI 审查循环：通过 `review attach` / `review stop` / `review status` / `review resume`（由 `/sagittarius:gitflow` 指引调用插件 `cli.py review ...`）接管、停止或恢复。

## 内容

| 路径 | 作用 |
| --- | --- |
| `microscopium/` | 核心库：`check` 装饰器、绑定收集、TLC / Lean 检查器、缓存、CLI 与 pytest 插件 |
| `tests/` | 单元与集成测试 |
| `examples/` | Lake 项目绑定与 Lean 证明检查示例 |
| `GLOSSARY.md`、`docs/adr/` | 领域术语文档与设计决策记录 |
| `AGENTS.md` | 仓库入口说明（保留 `mattpocock-skills` 的 `## Agent skills` 配置与开发工作流指引） |
| `docs/agents/` | `issue-tracker.md`、`triage-labels.md`、`domain.md`（`mattpocock-skills` 工程技能配置，非 Sagittarius 功能） |
| `.claude/settings.json` | 声明并启用 `mattpocock-skills` 与 `pstack` 插件（不注册仓库本地 hooks） |
| `.claude/rules/pstack-models.md` | 项目级 pstack 模型规则（Claude Code 自动加载） |
| `.github/sagittarius/`、`.github/workflows/git-flow-lint.yml`、`issue-branch-lifecycle.yml`、`claude-review.yml` | Sagittarius 插件部署的 CI 与分支生命周期资产 |
| `.github/workflows/ci.yml` | Microscopium 自身的 CI：单元测试（`make test`）与 Lean 多版本 `Audit.lean` 兼容测试（`make test-lean-compat`） |
| `Makefile` | 仅保留 Microscopium 任务：`help`、`test`、`check`、`test-lean-compat` |
