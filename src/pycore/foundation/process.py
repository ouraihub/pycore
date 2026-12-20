"""Start an owned subprocess with child-only environment overrides."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol


class SpawnedProcess(Protocol):
    """Lifecycle handle owned by the caller of the launcher."""

    @property
    def pid(self) -> int: ...

    def poll(self) -> int | None: ...
    def wait(self, timeout: float | None = None) -> int: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...


class ProcessLauncher(Protocol):
    """Return a new, owned process, never a borrowed or preexisting instance."""

    def start(self, command: Sequence[str], cwd: Path) -> SpawnedProcess: ...


class SubprocessLauncher:
    """Launch without a shell; callers supervise and release the process."""

    def __init__(self, *, env_overrides: Mapping[str, str] | None = None) -> None:
        self._env_overrides = dict(env_overrides) if env_overrides else None

    def start(self, command: Sequence[str], cwd: Path) -> SpawnedProcess:
        env = None
        if self._env_overrides is not None:
            env = os.environ.copy()
            env.update(self._env_overrides)
        return subprocess.Popen(command, cwd=cwd, env=env)
