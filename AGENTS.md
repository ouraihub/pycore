# AGENTS.md

AI 编码助手的行为准则。本项目由 AI 维护和开发。

## 项目概览

pycore 是 Python 共享基础库，为所有 OurAIHub Python 项目提供：CLI 骨架、结构化日志、配置加载、HTTP 客户端、通知、并发、异常体系、重试。

**定位**：纯通用工具，不含业务逻辑。下游项目通过 `uv add` 引入。

## 开发环境

```bash
uv sync --locked --extra dev  # 安装基础开发依赖
uv run --locked --extra dev pytest tests/test_core.py
uv run --locked --extra dev ruff check src tests
```

## 架构约束

- **零业务逻辑** — 不放 AI 调用、Playwright、fetcher 实现等业务代码
- **最少依赖** — 默认运行时只依赖 Typer。Windows GUI 的原生依赖只在 `gui` extra 中声明，不从根包加载。
- **按职责分包** — 共用基础能力放 `foundation/`，CLI 入口与脚手架放 `cli/`。已公开的单文件组件保持独立，不为一个文件另建目录。
- **公开入口** — 通用 API 从根 `__init__.py` 导出；独立组件使用 README 中的公开导入路径。内部目录不构成公共 API。

## 代码规范

### 必须遵守

- 所有函数有类型注解（参数 + 返回值）
- 所有模块有 docstring
- 用 `from __future__ import annotations`
- 日志用 `pycore.logger()`，不用 print
- 应用层异常继承 `pycore.AppError`；配置错误使用同一个公开 `ConfigError`。传输组件可保留自己的异常类型，在应用边界转换。
- 新功能必须有测试

### 风格

- ruff 规则：`E, F, I, N, UP, ANN, B, SIM`（ANN401 忽略）
- Python 行宽目标 88、常规上限 100；职责、行数和例外规则见 [工程规范](docs/reference/engineering.md#设计原则与规模)。
- 用 dataclass 而不是 dict 传递结构化数据
- 用 `|` 语法而不是 `Optional[]`（Python 3.11+）

## 文件放置规范（严格遵守）

**白名单制** — 只允许在以下位置创建/修改文件：

| 路径 | 允许放什么 | 禁止 |
|------|-----------|------|
| `src/pycore/` | Python 模块、按职责分组的子包、`py.typed` | 业务代码、构建产物 |
| `tests/` | 测试文件（`test_*.py`） | 子目录、fixture 数据文件 |
| `docs/` | Markdown 文档 | 代码文件 |
| 根目录 | 仅配置文件（见下方列表） | 新建任何其他文件 |

**根目录允许的文件（完整列表，不得新增）：**

```
README.md
AGENTS.md
pyproject.toml
uv.lock
.gitignore
.python-version
```

**绝对禁止：**

- ❌ 在根目录创建新文件夹（`utils/`、`scripts/`、`lib/`、`examples/` 等）
- ❌ 创建 `__pycache__`、`.venv`、`dist/` 等构建产物
- ❌ 创建临时文件、scratch 文件、notebook 文件
- ❌ 在 `tests/` 下创建子目录

**如果需要新模块：**

1. 优先放入已有职责包；独立能力可使用一个模块，不按行数机械分包。
2. 手写文件超过 300 行必须审查职责，超过 500 行不得交付；不机械拆分。

**如果需要新文档：**

1. 放在 `docs/` 下，Markdown 格式

## 修改代码时

### 新增模块

1. 在 `src/pycore/` 下按职责落位。
2. 在相应公共入口导出约定的 API。
3. 在 `tests/test_core.py` 中添加测试类 `TestXxx`
4. 在 `README.md` 模块一览表中添加一行
5. 跑 `uv run ruff check src/ && uv run pytest` 确认通过

### 修改已有模块

- 不改公共 API 签名（除非明确要求）
- 不删已有测试
- 改完跑 lint + 测试

### 提交规范

```
feat: 新功能
fix: 修复
docs: 文档
refactor: 重构（不改行为）
test: 测试
```

## 测试

```bash
uv run pytest -v              # 全部
uv run pytest -k "TestRetry"  # 单个类
uv run pytest --tb=short      # 简短错误
```

基础行为在 `tests/test_core.py`，GUI 合同测试在 `tests/test_gui_*.py`。支持的 Windows 解释器上收集 GUI 测试须同时安装 `dev` 与 `gui` extras；缺失依赖不能算跳过或通过。完整命令见 [GUI 接入指南](docs/how-to/gui-testing.md#pytest-接入)。基础测试按模块分 class：
- `TestResult`
- `TestConfig`
- `TestLogger`
- `TestErrors`
- `TestConcurrent`
- `TestRetry`

## 文件结构

模块落位与依赖方向见 [架构设计](docs/explanation/architecture.md#模块结构)。
测试保留在 `tests/`，下游以[公开组件参考](docs/reference/components.md)和 [GUI 接入指南](docs/how-to/gui-testing.md)的导入为准。

## 关键设计决策

| 决策 | 原因 |
|------|------|
| Typer 做 CLI | 类型注解自动生成参数，不用写 argparse |
| 任务发现 | 下游提供 `tasks/` 模块及 `run()` 或 `typer.Typer()`，不改入口 |
| JSON 日志到 stderr | stdout 留给 Result 输出，GitHub Actions 能解析 JSON |
| RESULT_FILE 环境变量 | Actions 读文件回调，本地不写文件 |
| urllib 不用 requests | 零额外依赖 |
| errors 带 context kwargs | 异常可序列化为 JSON，方便日志和回调 |

## 规范文档

- `docs/reference/engineering.md` — 设计、规模、日志与异常规范（必读）
- `docs/explanation/architecture.md` — 依赖方向、模块职责与扩展点
- 其他文档按任务查阅 [README 文档索引](README.md#文档)；规划页不是已实现 API 的依据。
