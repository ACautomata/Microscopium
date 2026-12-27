# 0006 Lean 4 使用项目工具链和 Lake 增量构建

Lean 结果取决于导入模块、工具链及项目构建设置。只缓存源文件内容可能复用已过期的证明结论，因此首版将 [ADR-0003](0003-serializable-results-content-addressed-cache.md) 的结果缓存限定于 TLC，两个后端均保留可序列化结果。

## 环境与执行

- 绑定路径相对于声明装饰器的 Python 文件解析。导入和列举绑定时不运行工具链。执行每条绑定时，从 Lean 文件所在目录向上寻找最近的 `lakefile.lean` 或 `lakefile.toml`。允许绑定用 `project_root` 显式指定包含该文件的 Lake 根目录，指定无效时返回 `ERROR`。
- 使用本机 PATH 中的工具，推荐通过 Elan 安装并用 `lean-toolchain` 固定版本。独立文件在所在目录运行 Lean，项目在根目录通过 [Lake](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/) 运行。记录实际 Lean 版本。Microscopium 不安装工具链、不主动升级依赖。Elan 和 Lake 自身可能下载工具链或依赖。
- 项目先按目标模块构建所需依赖，再在 Lake 环境中按项目选项检查源文件并审计声明。避免构建无关目标。无法解析模块或构建失败时报告诊断，禁止静默退回独立模式。工具缺失或无法获取所需工具链返回 `UNAVAILABLE`。
- 每条绑定的时限覆盖工具探测、构建、检查和审计，默认不限时。绑定和调用方均设置时取较短者。超时终止相关进程并返回 `TIMEOUT`。
- 每次重新审计 Lean 目标，允许 Lake 复用有效构建产物。`--no-cache` 和 `force=True` 仅控制 Microscopium 自身的缓存。

## 批量执行

函数入口执行全部绑定并返回套件结果，单条绑定入口返回单条结果。按收集顺序逐条执行，失败后继续。CLI 使用可重复的 `--language tla` 和 `--language lean` 筛选，pytest 使用 `--microscopium` 启用，每条绑定生成一项测试。结果标明语言、来源、目标和诊断，保留后端特有的公理依赖或反例轨迹。

沿用 CLI 退出码。用法或收集错误为 2。运行后有 `UNPROVEN`、`VIOLATED`、`ERROR` 或 `TIMEOUT` 返回 1，否则有 `UNAVAILABLE` 返回 3，其余返回 0。空套件明确显示零条绑定。
