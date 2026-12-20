"""Tests for pycore."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Never
from unittest.mock import patch

import pytest

from pycore import (
    AppError,
    ConfigError,
    ExternalServiceError,
    Registry,
    Result,
    TaskResult,
    TraceContext,
    ValidationError,
    configure_logging,
    create_app,
    env,
    gather_async,
    load_dotenv,
    logger,
    output_result,
    require_env,
    run_async,
    run_batch,
    run_parallel,
)
from pycore.retry import retry


class TestResult:
    def test_ok(self) -> None:
        r = Result.ok("hello")
        assert r.success is True
        assert r.output == "hello"
        assert r.error == ""

    def test_fail(self) -> None:
        r = Result.fail("boom")
        assert r.success is False
        assert r.output == ""
        assert r.error == "boom"

    def test_output_result_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        output_result(Result.ok("test output"))
        assert "test output" in capsys.readouterr().out

    def test_output_result_file(self, tmp_path: Path) -> None:
        f = tmp_path / "result.txt"
        with patch.dict(os.environ, {"RESULT_FILE": str(f)}):
            output_result(Result.ok("file content"))
        assert f.read_text() == "file content"


class TestConfig:
    def test_env_default(self) -> None:
        assert env("NONEXISTENT_KEY_XYZ", default="fallback") == "fallback"

    def test_env_cast_int(self) -> None:
        with patch.dict(os.environ, {"TEST_PORT": "8080"}):
            assert env("TEST_PORT", default=0, cast=int) == 8080

    def test_env_cast_bool(self) -> None:
        with patch.dict(os.environ, {"TEST_DEBUG": "true"}):
            assert env("TEST_DEBUG", default=False, cast=bool) is True

    def test_require_env_missing(self) -> None:
        with pytest.raises(ConfigError) as caught:
            require_env("DEFINITELY_NOT_SET_XYZ")
        assert caught.value.to_dict() == {
            "code": "CONFIG_ERROR",
            "message": "Required environment variable 'DEFINITELY_NOT_SET_XYZ' is not set",
        }

    @pytest.mark.parametrize("cast", [int, bool])
    def test_invalid_cast_does_not_expose_value(
        self, monkeypatch: pytest.MonkeyPatch, cast: type[int] | type[bool]
    ) -> None:
        monkeypatch.setenv("PYCORE_TEST_SETTING", "sensitive-value")
        with pytest.raises(ConfigError, match="Invalid environment value") as caught:
            env("PYCORE_TEST_SETTING", cast=cast)
        assert caught.value.to_dict()["field"] == "PYCORE_TEST_SETTING"
        assert "sensitive-value" not in str(caught.value)

    def test_require_env_present(self) -> None:
        with patch.dict(os.environ, {"MY_KEY": "val"}):
            assert require_env("MY_KEY") == "val"

    def test_load_dotenv(self, tmp_path: Path) -> None:
        dotenv = tmp_path / ".env"
        dotenv.write_text('FOO_TEST=bar\n# comment\nBAZ_TEST="quoted"')
        load_dotenv(str(dotenv))
        assert os.environ.get("FOO_TEST") == "bar"
        assert os.environ.get("BAZ_TEST") == "quoted"
        # Cleanup
        del os.environ["FOO_TEST"]
        del os.environ["BAZ_TEST"]


class TestLogger:
    def test_import_defers_logging_and_first_debug_uses_current_environment(self) -> None:
        script = '''
import logging
import os
import pycore

namespace = logging.getLogger("pycore")
log = pycore.logger("probe")
assert not namespace.handlers
os.environ["LOG_LEVEL"] = "DEBUG"
log.debug("First message")
'''
        result = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, check=True,
            timeout=5,
        )
        messages = [json.loads(line) for line in result.stderr.splitlines()]
        assert [(item["level"], item["module"], item["msg"]) for item in messages] == [
            ("debug", "probe", "First message"),
        ]

    def test_structured_output(self) -> None:
        import io

        configure_logging(level="INFO")
        trace = TraceContext.root().child()
        log = logger("test_mod2", fields=("key", "level"), trace=trace)
        # Capture by adding a temporary handler
        buf = io.StringIO()
        handler = logging.StreamHandler(buf)
        handler.setFormatter(logging.getLogger("pycore").handlers[0].formatter)
        logging.getLogger("pycore").addHandler(handler)
        try:
            try:
                raise RuntimeError("private input")
            except RuntimeError:
                log.exception(
                    "hello", key="value", secret="private token", extra={"level": "spoof"}
                )
            output = buf.getvalue()
            data = json.loads(output.strip())
            assert data["level"] == "error"
            assert data["error_type"] == "RuntimeError"
            assert data["trace_id"] == trace.trace_id
            assert data["span_id"] == trace.span_id
            assert data["parent_span_id"] == trace.parent_span_id
            assert "private" not in output
            assert data["msg"] == "hello"
            assert data["module"] == "test_mod2"
            assert data["key"] == "value"
        finally:
            logging.getLogger("pycore").removeHandler(handler)


class TestLogLevel:
    def test_priority_and_invalid_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("LOG_LEVEL", "bad-env")
        try:
            assert configure_logging(preference="debug").source == "preference"
            assert logging.getLogger("pycore").level == logging.DEBUG
            monkeypatch.setenv("LOG_LEVEL", "warning")
            assert configure_logging(preference="debug").name == "WARNING"
            assert configure_logging(level="error").source == "explicit"
            with pytest.raises(ConfigError, match="Invalid explicit log level"):
                configure_logging(level="bad-cli")
            assert logging.getLogger("pycore").level == logging.ERROR
        finally:
            monkeypatch.delenv("LOG_LEVEL", raising=False)
            configure_logging()


class TestTaskDiscovery:
    def test_missing_package_preserves_builtin_commands(self) -> None:
        from typer.testing import CliRunner

        app = create_app("probe", tasks_package="_pycore_no_tasks.subpackage")
        result = CliRunner().invoke(app, ["callback", "--help"])
        assert result.exit_code == 0
        assert "--file" in result.stdout

    @pytest.mark.parametrize("statement", [
        "import _pycore_missing_task_dependency", "raise ImportError('task import failed')",
    ])
    def test_existing_package_import_failure_is_not_hidden(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, statement: str
    ) -> None:
        package = tmp_path / "_pycore_broken_tasks"
        package.mkdir()
        (package / "__init__.py").write_text(statement, encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        with pytest.raises(ImportError, match="_pycore_missing_task_dependency|task import failed"):
            create_app("probe", tasks_package=package.name)


class TestErrors:
    def test_app_error_context(self) -> None:
        e = ValidationError("bad input", field="email", value="xxx")
        assert e.code == "VALIDATION_ERROR"
        assert e.message == "bad input"
        assert e.context == {"field": "email", "value": "xxx"}

    def test_to_dict(self) -> None:
        e = ExternalServiceError("API down", service="feishu", status=502)
        d = e.to_dict()
        assert d["code"] == "EXTERNAL_SERVICE_ERROR"
        assert d["service"] == "feishu"
        assert d["status"] == 502

    def test_context_cannot_replace_error_code(self) -> None:
        error = ValidationError("bad input", code="spoof", field="email")
        assert error.to_dict() == {
            "code": "VALIDATION_ERROR", "message": "bad input", "field": "email",
        }

    def test_inheritance(self) -> None:
        e = ValidationError("x")
        assert isinstance(e, AppError)
        assert isinstance(e, Exception)


class TestConcurrent:
    def test_run_parallel(self) -> None:
        results = run_parallel({
            "a": lambda: "hello",
            "b": lambda: 42,
        })
        assert len(results) == 2
        values = {r.key: r.value for r in results}
        assert values["a"] == "hello"
        assert values["b"] == 42

    def test_run_parallel_error(self) -> None:
        def fail() -> Never:
            raise ValueError("boom")

        results = run_parallel({"ok": lambda: 1, "bad": fail})
        by_key = {r.key: r for r in results}
        assert by_key["ok"].success is True
        assert by_key["bad"].success is False
        assert "boom" in by_key["bad"].error

    def test_run_batch(self) -> None:
        results = run_batch([1, 2, 3], lambda x: x * 2, label="double")
        assert all(r.success for r in results)
        assert sorted(r.value for r in results) == [2, 4, 6]

    def test_run_parallel_actually_parallel(self) -> None:
        def slow() -> bool:
            time.sleep(0.1)
            return True

        start = time.time()
        results = run_parallel({f"t{i}": slow for i in range(5)}, max_workers=5)
        elapsed = time.time() - start
        assert elapsed < 0.3  # 5 tasks × 0.1s should finish in ~0.1s with 5 workers
        assert all(r.success for r in results)

    def test_run_async(self) -> None:
        results = asyncio.run(run_async({"x": lambda: "async_val"}))
        assert results[0].success is True
        assert results[0].value == "async_val"

    def test_gather_async(self) -> None:
        async def double(n: int) -> int:
            return n * 2

        async def main() -> list[TaskResult]:
            return await gather_async({"a": double(3), "b": double(5)})

        results = asyncio.run(main())
        values = {r.key: r.value for r in results}
        assert values["a"] == 6
        assert values["b"] == 10


class TestRetry:
    def test_succeeds_first_try(self) -> None:
        call_count = 0

        @retry(max_attempts=3, delay=0)
        def succeed() -> str:
            nonlocal call_count
            call_count += 1
            return "ok"

        assert succeed() == "ok"
        assert call_count == 1

    def test_retries_then_succeeds(self) -> None:
        call_count = 0

        @retry(max_attempts=3, delay=0, exceptions=(ValueError,))
        def flaky() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("not yet")
            return "done"

        assert flaky() == "done"
        assert call_count == 3

    def test_exhausts_retries(self) -> None:
        @retry(max_attempts=2, delay=0, exceptions=(RuntimeError,))
        def always_fail() -> Never:
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            always_fail()

    def test_does_not_catch_other_exceptions(self) -> None:
        @retry(max_attempts=3, delay=0, exceptions=(ValueError,))
        def wrong_error() -> Never:
            raise TypeError("wrong")

        with pytest.raises(TypeError):
            wrong_error()


class TestRegistry:
    def test_register_and_get(self) -> None:
        r = Registry("test")

        @r.register
        class Foo:
            name = "foo"

        assert r.get("foo") is not None
        assert r.get("foo").name == "foo"
        assert r.get("bar") is None

    def test_all_and_names(self) -> None:
        r = Registry("test")

        @r.register
        class A:
            name = "a"

        @r.register
        class B:
            name = "b"

        assert r.names() == ["a", "b"]
        assert len(r.all()) == 2

    def test_find(self) -> None:
        r = Registry("test")

        @r.register
        class X:
            name = "x"
            val = 10

        @r.register
        class Y:
            name = "y"
            val = 20

        found = r.find(lambda item: item.val == 20)
        assert found is not None
        assert found.name == "y"

    def test_contains_and_len(self) -> None:
        r = Registry("test")

        @r.register
        class Z:
            name = "z"

        assert "z" in r
        assert "nope" not in r
        assert len(r) == 1
