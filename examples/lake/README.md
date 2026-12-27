# 从 Lake 模块到差异报告

在仓库根目录执行，先安装本地包（`python -m pip install -e .`），并确保 PATH
中有 Lake 和 Lean 4.37.1。本例无需 Mathlib。只在可信检出中运行，收集会导入
Python 模块，验证会执行 Lake 项目代码。

[`increments.py`](increments.py) 中，`Counter.add` 同时绑定增长性和正值性，
`Counter.next` 也绑定 [`Demo.grow`](Demo.lean)。三条关系各有独立 ID。
`Condition` 记录自然数适用域，`mapping` 将 Python 的 x 对应到 Lean 的 n。
这些字段仅作数据。调用方仍须检查输入和实现。

## CLI

`tests.json` 是演示用的证据样本，对应 `Counter().add(0) == 1` 和
`Counter().next(1) == 2`。实际使用时从本次测试执行结果生成该文件。
每个测试 ID 关联一个对象，包含 `status`（passed、failed、skipped、missing）
及可选的 `reason` 字符串。Microscopium 不会代跑这些测试。

```sh
root="$(pwd)/examples/lake"
microscopium run --json --project "demo=$root" --evidence "$root/tests.json" \
  "$root/increments.py" > report.json

microscopium manifest --strict --project "demo=$root" --evidence "$root/tests.json" \
  --require grow --require positive --require next \
  "$root/increments.py" > before.json
```

在独立检出中更改实现或声明，保留稳定 ID。用相同的必需目标和新证据重新生成
清单，保存为 `after.json`，再运行 `microscopium diff before.json after.json`。
例如仅删除 `next` 方法上的装饰器，严格清单返回 1，缺口包含
`missing_relation` 和 `next`，差异中该 ID 标为 `removed`。差异命令本身不作审批。
也可重复使用 `--require-function increments.Counter.add` 等参数指定必需函数。

## Python API

```python
from pathlib import Path
from microscopium import CheckRunner, Evidence, Manifest, SpecRegistry, Verdict

root = Path("examples/lake").resolve()
bindings = SpecRegistry().collect(root / "increments.py")
projects = {"demo": root}
evidence = Evidence.from_json((root / "tests.json").read_text())
suite = CheckRunner(projects=projects, evidence=evidence).verify_all(bindings)
Path("report.json").write_text(suite.to_json())
current = Manifest.build(
    bindings, projects=projects, evidence=evidence, strict=True,
    required=["grow", "positive", "next"],
)
if Path("before.json").exists():
    baseline = Manifest.from_json(Path("before.json").read_text())
    print(baseline.diff(current)["changes"])
print(current.coverage["gaps"])
if not (current.passed and suite.tests_passed and
        all(result.verdict == Verdict.PASSED for _, result in suite.entries)):
    raise SystemExit(1)
```

## 兼容性和判定

- 原有路径式 Lean 和 TLA+ 绑定仍可混用。清单只包含带 Relation 的 Lean
  模块绑定。模块声明使用逻辑项目名，调用方提供可信绝对根目录。
- 普通筛选可以返回零项。严格清单检查空收集、源码解析和测试证据，
  通过外部维护的目标列表发现删绑。清单不执行证明审计，CI 需要同时检查
  `run` 和 `manifest` 的退出码。
- `run` 不传证据时沿用原证明判定。传入证据时，关联测试缺失、失败或跳过
  会导致退出码 1，报告单独保留证明结论。缺失工具链通常返回 3。
  证明通过无法保证 Python 实现正确。
- 报告和清单的 `schema_version` 均为 1。用 `SuiteResult.from_json` 读取报告，
  旧报告缺失的版本以 `None` 表示。锁定下游依赖时使用合入 develop 后的完整
  Git 提交 SHA，另行固定 Lean 工具链和 Lake 依赖。
