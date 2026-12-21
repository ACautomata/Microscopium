# 0002 v1 仅支持 TLC 后端，并固定 jar 版本

## 状态

已接受

## 背景

TLA+ 生态中有两个主流模型检验后端：TLC（官方显式状态模型检验器，`tla2tools.jar`）与 Apalache（符号模型检验器）。两者的配置方式与输出格式差异很大：TLC 使用 `.cfg` 的 `SPECIFICATION`/`INVARIANT`/`PROPERTY`，Apalache 使用自己的 MC 模块格式。

同时，TLA+ 工具链需要 Java 运行时，而用户机器上未必已安装 `tla2tools.jar`。若要求用户自行准备，会严重削弱"开箱即用"的声明式体验；若允许用户任意指定版本，则不同环境的行为不可复现。

## 决策

- v1 只实现 TLC 一个后端，并定义一个 `Checker` 协议（输入：规格、配置、检查选项；输出：结构化 `CheckResult`）作为扩展点，后续可接入 Apalache 而不改核心。
- 核心代码中固定一个经过测试的 TLC 版本常量，其下载地址与 sha256 写死；升级版本通过发版修改常量完成。
- 首次需要时自动从官方 Release 下载 `tla2tools.jar`，校验 sha256 后原子落盘到 `~/.cache/tlacheck/`。
- 提供 `TLACHECK_JAR` 环境变量或显式配置覆盖 jar 路径（覆盖时跳过下载与校验），服务于内网与离线环境。
- Java 运行时由用户提供；未安装 Java 或下载失败时，返回 `UNAVAILABLE` Verdict，错误信息给出确切 URL 与手动放置路径。
- TLC 实际的检验目标完全由 `.cfg` 决定；装饰器的 `operator` 参数只是元数据，不传递给 TLC。

## 后果

- 可复现性优先于版本自由度：同一项目在不同机器上使用同一 TLC 版本。
- 需要联网的首跑体验；离线环境需预置 jar 或配置覆盖路径。
- 后端扩展通过 `Checker` 协议实现，无需改动绑定、收集与结果模型。
