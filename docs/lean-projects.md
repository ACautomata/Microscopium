# 在 Lake 项目中检查 Lean 4 证明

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
执行检查时在项目根目录探测 Lean 版本，用 Lake 准备所需依赖、按项目参数编译目标，
并在 Lake 环境中审计本次编译生成的模块。可复用 Lake 增量构建产物。每次执行都重新检查证明。
绑定的 `timeout` 与调用方时限取较短值，覆盖探测到审计的全过程。首次构建 Mathlib 可能较慢，
可先按项目说明准备构建缓存。

仅检查可信项目。Lake 配置、依赖及 Lean 代码可能在本机执行，Microscopium 不提供沙箱，
不主动安装工具链或升级依赖。Elan 和 Lake 自身可能联网下载工具链、依赖或构建产物。
检查通过仅适用于手写规格，不能证明 Python 实现与之相符。
