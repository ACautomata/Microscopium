# Glossary

本项目的领域术语。只描述概念，不描述实现。

## Spec (规格)

一份手写的 TLA+ 模块及其配套的 TLC 配置，用来刻画某个 Python 可调用对象所属算法的行为。规格是模型的权威定义，不随 Python 代码自动生成。

## Check Decorator (`check`)

用户写在函数或方法上的声明式装饰器，用来建立 Spec Binding。它不改变被装饰函数的调用行为，也不在导入时访问文件系统。

## Spec Binding (规格绑定)

一条可执行的声明：某个 Python 函数或方法由哪一份 Spec 建模。绑定不验证函数与规格是否一致，也不参与该函数的调用路径；它的作用是让 Spec 可发现、可批量运行、可追溯。

## Binding Convention (绑定约定)

当绑定未显式给出规格位置或 operator 名时，用于确定它们的默认规则。

## Check Run (一次检查)

对单条 Spec Binding 调用一次 Checker 的完整过程，产出一个 Check Result。

## Checker (检查器)

执行模型检验的技术后端。它接收一份 Spec 与一组检查选项，返回一个 Check Result。同一份 Spec 可被不同 Checker 检验。

## Check Options (检查选项)

一次 Check Run 的技术参数（如并发 worker 数、是否检查死锁、时限）。它们影响检验过程，不改变 Spec 的语义。

## Check Result (检查结果)

一次 Check Run 的产出：结论、所选 Verdict、反例轨迹（若有）、失败原因与原始输出。

## Verdict (结论)

Check Result 的分类：

- `PASSED` — 检验正常结束，未违反任何性质。
- `VIOLATED` — 违反不变式、性质或出现死锁，附反例轨迹。
- `TIMEOUT` — 超过给定时限。
- `ERROR` — 规格或配置本身有问题（文件缺失、语法错误、未定义 operator 等）。
- `UNAVAILABLE` — 环境问题，Checker 无法运行（如 Java 缺失、工具链获取失败）。

## Counterexample Trace (反例轨迹)

`VIOLATED` 时由 Checker 给出的一串状态序列，展示性质被破坏的路径。每条状态是变量到取值的映射。

## Collector / Suite (收集器 / 套件)

无全局状态的绑定收集对象：从函数、类、模块或目录中收集 Spec Binding，并按顺序逐条执行 Check Run，产出 Suite Result。

## Check Runner (执行器)

负责对单条 Spec Binding 或一个收集器产出的全部绑定执行 Check Run 的对象，产出 Check Result 或 Suite Result。

## Suite Result (套件结果)

一次批量检查的汇总，包含每条绑定的 Check Result 及其顺序。
