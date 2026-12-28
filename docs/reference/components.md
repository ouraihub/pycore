# pycore 公开组件

按公开导入路径查找组件；运行步骤见文末链接。

## 组件一览

| 模块 | 导入方式 | 用途 |
|------|---------|------|
| Registry | `from pycore import Registry` | 泛型注册表（装饰器注册 + 按名查找 + 分发） |
| Result | `from pycore import Result, output_result` | 统一任务结果 + RESULT_FILE 输出 |
| Logger | `from pycore import logger` | 结构化 JSON 日志（kwargs 即字段） |
| Config | `from pycore import env, require_env, load_dotenv` | 环境变量加载 + 类型转换 |
| HTTP | `from pycore.http import get, post, HttpError` | HTTP 客户端（重试 + 超时） |
| Notify | `from pycore.notify import notify` | 通知发送（Telegram/飞书） |
| Retry | `from pycore.retry import retry` | 通用重试装饰器（指数退避） |
| Concurrent | `from pycore import run_parallel, run_batch, TaskResult` | 多线程 + 异步 |
| Errors | `from pycore import AppError, ExternalServiceError, ...` | 统一异常层级 |
| Constants | `from pycore import constants` | 通用常量 |
| CLI | `from pycore import create_app` | Typer + 自动扫描 `tasks/` |
| Windows GUI | `from pycore.gui import GenericFrontend, UIASelector, WindowSpec` | 可选实窗测试；安装与会话入口见 [GUI 接入指南](../how-to/gui-testing.md) |

## 各组件用法

### Registry

```python
from pycore import Registry

fetchers = Registry("fetcher")

@fetchers.register
class JinaFetcher:
    name = "jina"
    def can_handle(self, url: str) -> bool:
        return url.startswith("http")
    def fetch(self, url: str) -> str: ...

# 使用
fetchers.get("jina")                          # 按名获取
fetchers.find(lambda f: f.can_handle(url))    # 按条件查找
fetchers.all()                                # 所有实例
fetchers.names()                              # ["jina", ...]
"jina" in fetchers                            # True
len(fetchers)                                 # 1
```

### Result

```python
from pycore import Result, output_result

result = Result.ok("内容", artifacts=["path/to/file.md"])
result = Result.fail("错误信息")

output_result(result)  # 打印到 stdout，如果设了 RESULT_FILE 也写文件
```

### Logger

```python
from pycore import logger

log = logger("my_module")
log.info("Fetching", event="fetch.start", timeout=30)
log.error("Fetch failed", event="fetch.failed", status=500)
# stderr JSON Lines: ts、level、module、msg 和结构化字段。
```

### Config

```python
from pycore import env, require_env, load_dotenv

load_dotenv()                                    # 加载 .env 文件
api_key = require_env("API_KEY")                 # 必填，缺失抛 ConfigError
timeout = env("TIMEOUT", default=30, cast=int)   # 可选，带类型转换
debug = env("DEBUG", default=False, cast=bool)
```

### HTTP

```python
from pycore.http import get, post, HttpError

resp = get("https://api.example.com/data", timeout=10, retries=3)
data = resp.json()

resp = post("https://api.example.com/submit", json={"key": "value"})

try:
    resp = get(url)
except HttpError as e:
    print(f"HTTP {e.status}")
```

### Notify

```python
from pycore.notify import notify

# 根据 NOTIFY_CHANNEL 环境变量自动选通道
notify("✅ 任务完成")
```

环境变量：`NOTIFY_CHANNEL=telegram|feishu`，`TELEGRAM_BOT_TOKEN`，`TELEGRAM_CHAT_ID`，`FEISHU_WEBHOOK_URL`

### Retry

```python
from pycore.retry import retry

@retry(max_attempts=3, delay=1.0, exceptions=(TimeoutError, ConnectionError))
def flaky_call():
    ...
```

### Concurrent

```python
from pycore import run_parallel, run_batch

# 多个不同任务并行
results = run_parallel({
    "a": lambda: fetch("https://a.com"),
    "b": lambda: fetch("https://b.com"),
}, max_workers=3)

# 同一函数批量执行
results = run_batch(urls, fetch_url, max_workers=5)

# 每个 result: TaskResult(key, success, value, error)
for r in results:
    if r.success:
        print(f"{r.key}: {r.value}")
```

### Errors

```python
from pycore import ValidationError, ExternalServiceError

raise ValidationError("Invalid URL", field="url")
raise ExternalServiceError("API failed", service="feishu", status=403)

# 异常层级：
# AppError → ConfigError / ValidationError / NotFoundError /
#            AuthError / ExternalServiceError / TimeoutError / RateLimitError
```

### CLI

```python
# __main__.py（3 行）
from pycore import create_app
app = create_app("myproject", tasks_package="tasks")
app()
```

自动扫描 `tasks/` 目录下的模块，每个模块导出 `app = typer.Typer()` 或 `def run()` 函数。

---

## 继续阅读

- [新项目教程](../tutorials/first-project.md)：创建项目和添加命令。
- [GUI 接入指南](../how-to/gui-testing.md)：Windows 实窗自动化能力和证据契约。
- [架构设计](../explanation/architecture.md)：依赖方向和扩展边界。
