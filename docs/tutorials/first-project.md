# 创建第一个 pycore 项目

从空目录创建一个命令行项目，然后添加并运行自己的命令。需要 Python 3.11 或更新版本以及 uv。

## 创建并运行

在新项目的父目录执行：

```bash
uv tool install "pycore @ git+https://github.com/ouraihub/pycore.git"
pycore myproject
cd myproject
uv sync
uv run python src/__main__.py hello world
```

预期 stdout 为 `Hello, world!`，结构化日志写到 stderr。脚手架生成的入口是 `src/__main__.py`，没有名为 `myproject` 的可导入包；这里直接运行生成的入口文件。

## 添加命令

新建 `src/tasks/describe.py`：

```python
import typer


def run(name: str = typer.Argument(..., help="项目名称")) -> None:
    """显示项目名称。"""
    typer.echo(f"项目：{name}")
```

```bash
uv run python src/__main__.py describe demo
```

预期 stdout 为 `项目：demo`。`create_app()` 会发现 `src/tasks/` 中的模块；模块名是命令名，入口无需修改。

```mermaid
sequenceDiagram
    participant User as 命令行
    participant Entry as src/__main__.py
    participant App as create_app / Typer
    participant Task as tasks.describe
    User->>Entry: describe demo
    Entry->>App: 创建命令应用
    App->>Task: 导入模块并注册 run
    Entry->>App: 调用应用
    App->>Task: run("demo")
    Task-->>User: 项目：demo
```

## 扩展前先读

- 组件和公开导入：[公开组件参考](../reference/components.md)。
- 新增通用能力或平台适配：[架构与扩展点](../explanation/architecture.md)。
- Windows 实窗场景：[GUI 测试指南](../how-to/gui-testing.md)。
- 脚手架会生成测试和 CI 示例。当前生成的示例仍引用模块启动方式；采用上述目录结构时，需改用文件入口。CI 模板中的 `--output` 是业务命令的参数，不是框架为所有命令自动提供的。
