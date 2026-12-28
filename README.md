# pycore

Python 项目的共享基础库：CLI 脚手架、结构化日志、配置、HTTP、并发、通知，以及可选的 Windows 实窗回归测试。

```bash
uv add "pycore @ git+https://github.com/ouraihub/pycore.git"
```

可复现构建应将 Git URL 固定到完整提交 SHA，并提交 `uv.lock`。仅在 Windows 实窗测试环境安装 `pycore[gui]`；支持版本和使用方法见 [GUI 测试指南](docs/how-to/gui-testing.md)。

## 文档

| 你要做什么 | 从这里开始 |
| --- | --- |
| 第一次创建项目并添加命令 | [教程：创建第一个项目](docs/tutorials/first-project.md) |
| 为 Windows 应用接入 pytest 实窗回归 | [操作指南：GUI 测试](docs/how-to/gui-testing.md) |
| 查公开导入、组件和示例 | [参考：公开组件](docs/reference/components.md) |
| 查代码、日志、异常和测试约定 | [参考：工程规范](docs/reference/engineering.md) |
| 判断新功能放在哪一层、应该扩展哪个接口 | [说明：架构与扩展点](docs/explanation/architecture.md) |
| 区分 GUI 现有能力和后续计划 | [规划：GUI 自动化](docs/plans/gui-automation.md) |

## 开发

在仓库根目录运行：

```bash
uv sync --locked --extra dev
uv run --locked --extra dev ruff check src tests
uv run --locked --extra dev pytest tests/test_core.py
```

改动 GUI 驱动、会话或 pytest 接入后，另按 [GUI 合同测试](docs/how-to/gui-testing.md#pytest-接入) 验证。应用的实窗场景在各自仓库维护，不能用框架合同测试替代。
