# pycore 架构设计

## 定位

Python 项目的共享基础库。提供 CLI 骨架、结构化日志、配置加载、HTTP 客户端、通知，以及可选的 Windows 实窗回归测试基础设施。

pycore 不包含业务逻辑。业务动作、页面语义、Markdown 规则和应用特有的菜单编排必须留在下游项目。

GUI 自动化也只提供平台能力，不提供应用业务流程；下游项目负责场景、业务控件选择器和结果断言。

## 设计决策

| 决策点 | 方案 |
|--------|------|
| CLI 框架 | Typer（类型注解自动生成 CLI） |
| 任务发现 | 自动扫描 `tasks/`；任务包可缺省，但已存在的包导入失败时保留原始错误 |
| 结果输出 | stdout + 可选 `RESULT_FILE` 环境变量 |
| 包管理 | uv + 独立 git 仓库 |
| 日志 | 结构化 JSON，输出到 stderr |
| 配置 | 环境变量 + .env，类型安全 |
| HTTP | urllib 封装（零额外依赖），重试+超时 |
| 通知 | Telegram/飞书，通过环境变量选择通道 |

## 模块结构

```text
src/pycore/
├── __init__.py      # 通用公共 API
├── py.typed         # PEP 561 类型标记
├── foundation/      # 日志、异常、配置、结果、常量、注册、并发
├── cli/             # create_app、任务发现、回调和项目脚手架
├── gui/             # 可选 Windows 实窗自动化、pytest、取证与报告
├── http.py          # HTTP 请求与传输异常
├── notify.py        # Telegram/飞书通知
└── retry.py         # 通用重试
```

箭头指向依赖。`foundation` 只依赖标准库；下游使用公开入口，而不是绕过接口调用内部模块。

```mermaid
flowchart LR
    app[下游 CLI] --> cli[pycore.cli]
    automation[下游 GUI 测试] --> gui[pycore.gui]
    cli --> foundation[pycore.foundation]
    cli --> http[pycore.http]
    notify[pycore.notify] --> http
    notify --> foundation
    retry[pycore.retry] --> foundation
    gui --> foundation
```

旧 `pycore.log`、`pycore.errors`、`pycore.config`、`pycore.registry`、`pycore.result`、`pycore.constants` 和 `pycore.concurrent` 的下游导入改为 `from pycore import ...`，不保留平铺模块副本。需要 `run_async` 或 `gather_async` 时，从根包导入。`require_env()` 缺值或空值时抛出根包导出的 `ConfigError`，可以用 `AppError` 统一捕获。

### GUI 测试能力的归属

GUI 实窗测试位于 `pycore.gui`；基础层不导入它，普通 `import pycore` 不加载 Win32、Pillow 或 pytest。支持版本、安装和证据契约见 [GUI 接入指南](../how-to/gui-testing.md)。

| 能力 | 复用边界 |
| --- | --- |
| 日志 | 共用 JSONL 编码、字段投影及追踪身份；GUI 保留每次会话的字段、输出文件与句柄生命周期。 |
| 异常 | `GuiTestError` 继承 `AppError`；窗口、焦点、断言和清理各有稳定错误码。CLI 退出码由 GUI 定义。 |
| 进程 | 复用 `foundation/process.py` 的无 shell 启动器和子进程环境覆盖；PID/HWND 校验、关闭策略与窗口操作由 GUI 持有。 |
| 报告 | 截图及元数据、场景记录与 `report.json` 保留 GUI 契约，不用 `Result` 替代。 |

## 扩展点

- **增加业务命令**：在下游提供 `run()` 或 `typer.Typer()`，不改 pycore 的任务发现。见[新项目教程](../tutorials/first-project.md)。
- **接入新的 Windows 应用**：先用 `GenericFrontend` 声明窗口身份，使用 `WindowDriver` 编写操作。业务选择器和断言留在应用；只有新增通用平台能力时才扩展驱动契约和合同测试。见 [GUI 接入指南](../how-to/gui-testing.md)。
- **改变基础能力**：先确认[公开组件入口](../reference/components.md)和下游调用者；新增依赖保持从 CLI 或 GUI 指向基础层。失败、资源与兼容约束见[工程规范](../reference/engineering.md)。

## 工具链和 Python 版本

包管理使用 uv，构建使用 Hatchling，静态检查使用 Ruff，测试使用 pytest。支持范围以 [`pyproject.toml`](../../pyproject.toml) 为准；GUI extra 有单独的平台和解释器限制。
