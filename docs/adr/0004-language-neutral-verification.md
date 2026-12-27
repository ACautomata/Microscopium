# 0004 TLA+ 与 Lean 4 共用语言无关的验证核心

Lean 4 的证明检查无需 TLC 配置，也没有模型检验中的状态轨迹。为避免把 TLC 的前提强加给其他语言，核心统一处理规格绑定、收集、执行和结果汇总，各语言负责解释规格及其检查条件。首版内置 TLA+ 和 Lean 4，暂不公开第三方插件协议。

## 影响

- 沿用 [ADR-0001](0001-binding-is-declaration-only.md) 的声明式边界。用户手写 Lean 4 定理和证明，组件不从 Python 生成证明义务，也不验证实现与规格的一致性。
- 同一函数可以同时绑定两种语言的规格，每条绑定独立执行并报告结果。
- [ADR-0002](0002-tlc-only-pinned-jar.md) 中仅支持 TLC 的限制缩小到 TLA+ 范围，TLC 工具链决策保持有效。
- 项目尚未正式发布，本次调整无需兼容旧接口或旧结果格式。

## 公开接口

发行包、Python 包和命令行统一使用 `microscopium`。保留一个 `@check` 装饰器，由规格对象区分语言，避免把各语言互不适用的参数混在同一个调用签名里。

```python
from microscopium import Lean, TLA, check

@check(TLA("Counter.tla", config="Counter.cfg"))
@check(Lean("Counter.lean", theorem="Counter.increment_correct"))
def increment(x: int) -> int:
    return x + 1
```

Lean 4 支持独立文件和 Lake 项目。省略 `theorem` 时检查整个文件，指定时须确认目标定理存在并检查其证明。

两种语言共用 Python API、CLI 的 `list` 和 `run`、pytest 集成及 JSON 结果格式。批量检查支持混合语言和按语言筛选。
