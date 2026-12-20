"""pycore CLI — project scaffolding tool."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from .scaffold import init_project

app = typer.Typer(name="pycore", no_args_is_help=True)


@app.command()
def init(
    name: Annotated[str, typer.Argument(help="Project name")],
    directory: Annotated[
        Path | None, typer.Option("--dir", help="Target directory (default: ./<name>)")
    ] = None,
) -> None:
    """Create a new pycore-based project."""
    root = init_project(name, directory)
    typer.echo(f"✅ Created project: {root}")
    typer.echo(f"\n  cd {root.name}")
    typer.echo("  uv sync")
    typer.echo(f"  uv run python -m {name} --help")


if __name__ == "__main__":
    app()
