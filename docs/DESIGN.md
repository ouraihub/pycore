# pycore 架构设计

## 定位

Python 项目的共享基础库。提供：CLI 骨架、结构化日志、配置加载、HTTP 客户端、通知。

**不包含**业务逻辑（AI 调用、Playwright、fetcher 实现等留在各项目）。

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

`foundation` 只依赖标准库，不依赖 Typer、CLI 或平台适配。CLI 使用基础能力和 HTTP；通知使用基础日志和 HTTP；重试使用基础日志。根包统一导出通用 API，`pycore.cli`、`pycore.http`、`pycore.notify` 和 `pycore.retry` 保留各自的公开入口。

旧 `pycore.log`、`pycore.errors`、`pycore.config`、`pycore.registry`、`pycore.result`、`pycore.constants` 和 `pycore.concurrent` 的下游导入改为 `from pycore import ...`，不保留平铺模块副本。需要 `run_async` 或 `gather_async` 时，从根包导入。`require_env()` 缺值或空值时抛出根包导出的 `ConfigError`，可以用 `AppError` 统一捕获。

### GUI 测试能力的归属

GUI 实窗测试位于 `pycore.gui`；基础层不导入它，普通 `import pycore` 不加载 Win32、Pillow 或 pytest。Windows CPython 3.13 使用 `pycore[gui]` 安装平台依赖，pytest 由测试项目自己声明。入口和证据契约见 [GUI 接入指南](GUI_AUTOMATION.md)。

| 能力 | 复用边界 |
| --- | --- |
| 日志 | 共用 JSONL 编码、字段投影及追踪身份；GUI 保留每次会话的字段、输出文件与句柄生命周期。 |
| 异常 | `GuiTestError` 继承 `AppError`；窗口、焦点、断言和清理各有稳定错误码。CLI 退出码由 GUI 定义。 |
| 进程 | 复用 `foundation/process.py` 的无 shell 启动器和子进程环境覆盖；PID/HWND 校验、关闭策略与窗口操作由 GUI 持有。 |
| 报告 | 截图及元数据、场景记录与 `report.json` 保留 GUI 契约，不用 `Result` 替代。 |

## 下游项目使用

### 安装

```toml
# pyproject.toml
[project]
dependencies = [
    "pycore @ git+https://github.com/ouraihub/pycore.git",
    "typer>=0.12",
]
```

### 项目结构

```
msgflow/python/
├── pyproject.toml
├── src/
│   ├── __main__.py      # 3 行：create_app + app()
│   └── tasks/
│       ├── __init__.py
│       ├── fetch.py     # @app.command()
│       ├── rewrite.py
│       └── publish.py
```

### 本地运行

```bash
uv run python -m msgflow fetch "https://example.com"
uv run python -m msgflow rewrite "https://example.com" --style lu-xun
uv run python -m msgflow --help
```

### GitHub Actions

```yaml
- uses: astral-sh/setup-uv@v4
- run: uv sync
- run: |
    RESULT_FILE=/tmp/result.txt \
    uv run python -m msgflow ${{ inputs.action }} "${{ inputs.target }}" ${{ inputs.extra_args }}
```

## 工具链和 Python 版本

包管理和开发环境使用 uv，构建使用 Hatchling，静态检查使用 Ruff，测试使用 pytest。发布支持范围以 `pyproject.toml` 的 `requires-python` 为准；开发验证可以选用较新的正式解释器，不等于提高下游最低版本。

## 下游项目集成规划

### msgflow（ohwiki/msgflow）

| 步骤 | 状态 | 说明 |
|------|------|------|
| 分支 `feat/python-use-pycore` 已引入 pycore | ✅ 完成 | log/config/http/Result 已在用 |
| 替换本地 `lib/registry.py` 为 `pycore.Registry` | ⏳ 待做 | 合并分支后执行 |
| GitHub Actions workflow 适配 | ⏳ 待做 | `feishu-task.yml` 改用 `uv run python src/run_task.py` |
| 删除 `python-legacy/` | ⏳ 待做 | 新版全部验证通过后 |

### wucurcheck（augmentcodehub/wucurcheck）

| 步骤 | 状态 | 说明 |
|------|------|------|
| 替换 `utils/logger.py` 为 `pycore.logger` | ⏳ 待做 | |
| 替换 `utils/notify.py` 为 `pycore.notify` | ⏳ 待做 | |
| 替换 `utils/config.py` 为根包的 `env` / `require_env` | ⏳ 待做 | |

### 未来新项目

直接按 `docs/COMPONENTS.md` 的模板搭建，不再重复造轮子。
