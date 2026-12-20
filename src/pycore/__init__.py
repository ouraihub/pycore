"""pycore — shared Python foundation for OurAIHub projects."""

from pycore.cli import create_app
from pycore.foundation import constants
from pycore.foundation.concurrent import (
    TaskResult,
    gather_async,
    run_async,
    run_batch,
    run_parallel,
)
from pycore.foundation.config import env, load_dotenv, require_env
from pycore.foundation.errors import (
    AppError,
    AuthError,
    ConfigError,
    ExternalServiceError,
    NotFoundError,
    OperationTimeoutError,
    RateLimitError,
    ValidationError,
)
from pycore.foundation.log import LogLevel, configure_logging, logger
from pycore.foundation.registry import Registry
from pycore.foundation.result import Result, output_result
from pycore.foundation.trace import TraceContext

TimeoutError = OperationTimeoutError

__all__ = [
    "Result",
    "output_result",
    "logger",
    "configure_logging",
    "LogLevel",
    "TraceContext",
    "Registry",
    "env",
    "require_env",
    "load_dotenv",
    "create_app",
    "run_parallel",
    "run_batch",
    "run_async",
    "gather_async",
    "TaskResult",
    "constants",
    "AppError",
    "ConfigError",
    "ValidationError",
    "NotFoundError",
    "AuthError",
    "ExternalServiceError",
    "TimeoutError",
    "RateLimitError",
]
