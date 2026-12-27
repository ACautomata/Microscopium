# Glossary

本项目的领域术语。只描述概念，不描述实现。

## Spec (规格)

用户手写的形式化验证材料，例如 TLA+ 模块及其模型检验配置，或 Lean 4 中的定理及其证明。规格独立于 Python 实现。

## Trusted Axioms (可信公理集)

一组允许证明依赖的公理。判断目标定理是否符合信任要求时，既要看直接依赖，也要看经其他声明引入的间接依赖。

## Check Decorator (`check`)

用户写在函数或方法上的声明式装饰器，用来建立 Spec Binding。它不改变被装饰函数的调用行为，也不在导入时访问文件系统。

## Spec Binding (规格绑定)

一个 Python 函数或方法与一份 **Spec** 的声明式关联。同一函数可以有多条不同语言的绑定，每条绑定独立产生 **Check Result**，检查通过也不能证明 Python 实现符合规格。

## Check Target (检查目标)

一条 **Spec Binding** 要求检查的范围。Lean 4 的检查目标可以是整份文件，也可以是文件中指定的定理；TLA+ 的检查目标由模型检验配置决定。

## Binding Convention (绑定约定)

当 **Spec Binding** 省略部分信息时，按规格语言确定默认值的规则。

## Check Run (一次检查)

对单条 Spec Binding 调用一次 Checker 的完整过程，产出一个 Check Result。

## Checker (检查器)

对 **Spec** 执行模型检验或证明检查的验证后端。同一种规格语言可以有多个检查器。

## Check Options (检查选项)

一次 Check Run 的技术参数（如并发 worker 数、是否检查死锁、时限）。它们影响检验过程，不改变 Spec 的语义。

## Check Result (检查结果)

一次 Check Run 的产出：结论、所选 Verdict、反例轨迹（若有）、失败原因与原始输出。

## Verdict (结论)

Check Result 的分类：

- `PASSED` — 规格满足本次检查的通过条件。
- `VIOLATED` — 模型检验发现不变式或性质被违反，或发现死锁，附反例轨迹。
- `TIMEOUT` — 超过给定时限。
- `UNPROVEN` — 证明未完成或依赖可信公理集之外的公理，命题的真假仍未确定。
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

## Relation (对应关系)

一条 Spec Binding 的可选说明。稳定标识由声明者指定，在一次收集内唯一，函数或定理重命名时保持不变。性质描述要验证的数学结论，前提描述适用域，映射记录参数或分支的对应方式，测试标识指向应提供的实现证据。前提仅供阅读，收集器和检查器均不执行其中的表达式。
