# pycore 工程规范

## 设计原则与规模

适用于 Python 包、CLI、测试、适配器及开发脚本。依赖方向和公开入口见 [架构设计](../explanation/architecture.md#模块结构)。使用 Python 的函数、对象与 `Protocol`，不照搬 C 的函数表或 ABI 规则。

| 原则 | Python 评审标准 |
| --- | --- |
| 单一职责（SRP） | 因同一规则或资源生命周期而变化的行为放在一起；同一状态或资源有一个所有者。文件短不等于职责单一。 |
| 开闭（OCP） | 沿已有的真实扩展点增加实现，由入口装配；语义变化先更新契约和调用方，不堆叠特殊分支。 |
| 里氏替换（LSP） | 实现接受契约允许的输入，保持结果、异常、所有权、线程、超时、取消和关闭语义。实际存在多个实现时复用适用的行为契约测试。 |
| 接口隔离（ISP） | 公共接口只提供消费者需要的能力，不暴露内部状态，不以空实现或假成功填补差异。 |
| 依赖倒置（DIP） | 消费侧定义必要的端口，组合根注入具体实现；基础层不依赖应用、CLI 或 GUI。纯计算和固定的模块内操作直接调用。 |

- **DRY**：规则、状态机、异常契约各有一个权威来源；只有变化原因相同的逻辑才共享抽象。
- **KISS / YAGNI**：先用模块函数、值对象或具体类。真实替换需求优先用窄 `Protocol`；单个行为用可调用对象，不为每个模块复制接口。
- **最少知识 / 组合复用**：依赖显式传入，不穿透私有状态、锁或句柄。优先组合，不靠继承把无关职责堆在一个管理类里。
- **关注点分离**：分开流程编排、IO、平台适配和展示；跨边界只传必要数据。资源接口说明拥有者、借用期限、同步或异步语义，以及失败和取消如何释放。优先使用 `with` / `async with` 或 `try/finally` 对称管理资源。

### 文件长度与排版

- 手写 `.py`、测试、fixture 和开发脚本最多 **500 物理行**；超过 **300 行必须审查职责**，函数约 **60 行**是审查信号，不是硬性拆分阈值。计数包含注释、空行和末尾无换行的非空行；CRLF 和 LF 各计一次。Markdown、第三方原样文件、可重生成文件及纯数据不套用代码上限，须能识别来源。
- 按状态、资源和变化原因拆分；不建 `part1`、不压缩排版或移动成另一大文件，不为了切文件而扩大公共 API。
- Python 用四空格缩进、一行一条语句、无行尾空白；常规行目标 **88 列**，上限 **100 列**。评审显示宽度时，通常 ASCII 一列、中文宽字符两列、组合附加符零列。现有 Ruff `E501` 是自动检查，不能替代针对显示宽度的审阅。长 URL、不可拆分诊断、原样测试数据的窄范围例外须记录位置、原因和替代检查，不关掉整个模块的检查。
- 交付时记录受影响文件行数、超过审查线的职责判断、例外及实际验证命令。仅文档修改核对链接、规则和示例，不声称运行时功能已实现。

## 日志规范

`logger()` 仅绑定记录器。第一次写日志或显式调用 `configure_logging()` 时才配置 stderr JSON Lines；首次自动配置读取当时的 `LOG_LEVEL`，默认 INFO。`configure_logging(level=..., preference=...)` 可调整未来记录的阈值并返回有效级别及来源；CLI 参数和偏好存储由各宿主管理，基础库不写用户偏好。

### 使用方式

```python
from pycore import logger

log = logger("module_name")

log.info("Task started", event="task.start", task_id="example")
log.warning("Using cached result", event="task.fallback", status=503)
log.error("Task failed", event="task.failed", code="OPERATION_FAILED")
```

`logger(name, fields=..., trace=...)` 可绑定调用方审查过的附加标量字段与不可变 `TraceContext`。默认扩展字段仅允许事件、错误码、状态、计数、耗时及重试摘要等；未声明字段会被丢弃。调用方必须传入安全的固定消息和安全字段值，框架不试图识别任意文本中的秘密。异常只记录类型。扩展字段不得覆盖日志头或追踪标识。使用 `TraceContext.root()` 建立独立操作，`child()` 建立共享 Trace ID 的子 span；同一个上下文可显式传到线程或任务。GUI 独立记录每次会话的根追踪。

### 输出格式

JSON Lines，输出到 stderr：

```json
{"ts":"2026-05-23T18:00:00","level":"info","module":"module_name","msg":"Task started","event":"task.start","task_id":"example"}
```

### 结构化与敏感数据

- 诊断用统一日志；stdout 留给 CLI 显式输出和 `Result`。边界记录以稳定事件名、模块、状态、错误码和耗时等字段表达，不从 `msg` 提取业务状态。显示文案不是协议字段；不得用日志驱动状态转换。
- 只记录白名单字段。禁止记录凭据、授权头、Cookie、带凭据 URL、用户正文、原始工具参数、SQL 绑定值；默认也不记录完整路径、上游响应或原始异常，先提取安全错误码或脱敏摘要。扩展字段不覆盖 `ts`、`level`、`module`、`msg` 等保留字段。
- 一个错误只由负责终结的边界记录一次；中间层补上下文、保留异常因果链，不逐层打印。同一操作应区分成功、失败、取消、超时及清理失败。正常取消不是错误；如果取消后清理失败，单独记录。高频路径避免逐事件日志。
- 有跨边界诊断需求时，定义明确的追踪上下文和字段类型，包括 `trace_id`、`span_id`、`parent_span_id`，以及适用的会话或请求 ID。独立操作建根追踪，线程、任务或队列交接显式传递上下文；可用 `contextvars` 作当前任务的访问便利，不用进程全局变量表示当前追踪，不以业务 ID 替代。记录接口发布前写明字段生命周期、所有权、脱敏和输出失败语义。
- GUI 会话的 JSONL、截图及报告是测试证据；通用日志复用不得丢失字段或会话级文件关闭义务。日志不参与产品行为，也不替代业务断言。

### 级别与过滤

| 级别 | 用途 |
| --- | --- |
| TRACE | 有界、脱敏的内部细节；现有入口不支持此级别 |
| DEBUG | 边界入口、出口、耗时和摘要 |
| INFO | 顶层操作、关键生命周期与正常结果；默认阈值 |
| WARNING | 可恢复的故障或降级 |
| ERROR | 非预期失败及清理失败 |
| CRITICAL | 当前组件无法继续运行；使用 Python `logging` 命名，不另建 FATAL 实现 |

严重性按上表从低到高，只输出达到阈值的记录。需要运行时设置的宿主，按 **显式 CLI 覆盖 > 环境变量 > 持久化偏好 > 默认 INFO** 解析，并公开有效值和来源。CLI 拒绝无效值；无效环境值诊断后忽略，无效持久化值诊断后用默认值且不覆盖磁盘；更新失败保留原值，临时覆盖不得写回。pycore 基础库不持有某个应用的用户偏好。等级变化只影响未来日志；不补造历史事件，不保证被过滤、未采集或第三方内部的追踪完整。

---

## 异常处理规范

### 异常层级

```
AppError (base)
├── ConfigError          # 配置缺失或无效
├── ValidationError      # 输入校验失败
├── NotFoundError        # 资源不存在
├── AuthError            # 认证/授权失败
├── ExternalServiceError # 外部服务调用失败（带 service + status）
├── TimeoutError         # 操作超时
└── RateLimitError       # 限流
```

### 使用方式

```python
from pycore import ExternalServiceError, ValidationError, require_env
from pycore.http import HttpError, post

# 配置缺失或为空时抛出根包导出的 ConfigError，也是 AppError 的子类。
api_key = require_env("API_KEY")

# 外部服务失败
try:
    resp = post(url, json=data)
except HttpError as e:
    raise ExternalServiceError(
        "Feishu API failed",
        service="feishu",
        status=e.status,
    ) from e

# 输入校验
if not url.startswith("http"):
    raise ValidationError("Invalid URL", field="url")
```

### 规则

| 规则 | 说明 |
|------|------|
| **不吞异常** | 处理、保留因果链后传播，或返回明确失败；只在终结边界记录一次 |
| **用具体异常** | 不要 `except Exception`，用具体的 `ExternalServiceError` 等 |
| **带上下文** | 异常构造时只传可公开的结构化字段；不要把异常上下文整体写入日志 |
| **边界处转换** | 在模块边界把第三方异常转成 pycore 异常 |
| **CLI 入口兜底** | 只在最外层（run_task / __main__）catch AppError 并输出 |

### 边界处转换示例

```python
# adapters/feishu.py — 模块边界
from pycore import ExternalServiceError
from pycore.http import post, HttpError

def publish_to_feishu(title: str, content: str) -> str:
    try:
        resp = post(FEISHU_API, json={"title": title, "content": content})
        return resp.json()["data"]["url"]
    except HttpError as e:
        raise ExternalServiceError(
            "Failed to publish to Feishu",
            service="feishu",
            status=e.status,
        ) from e
```

### CLI 入口兜底

```python
# __main__.py (app 由产品组合根提供)
import sys

from pycore import AppError, Result, logger, output_result

log = logger("main")

try:
    app()
except AppError as e:
    log.error("Task failed", code=e.code)
    output_result(Result.fail(e.message))
    sys.exit(1)
except Exception as e:
    log.error("Unexpected error", error_type=type(e).__name__)
    output_result(Result.fail("Unexpected error"))
    sys.exit(2)
```
