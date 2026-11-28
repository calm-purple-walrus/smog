"""Transient terminal feedback while policies run."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import TextIO

from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn


@contextmanager
def show_progress(
    stream: TextIO, *, enabled: bool, description: str = "Evaluating policies"
) -> Generator[Callable[[int, int, str | None], None] | None]:
    if not enabled:
        yield None
        return
    with Progress(
        SpinnerColumn(),
        TextColumn("{task.description}"),
        BarColumn(),
        TextColumn("{task.fields[counts]}", markup=False),
        console=Console(file=stream),
        transient=True,
        redirect_stdout=False,
        redirect_stderr=False,
    ) as progress:
        task = progress.add_task(description, total=None, counts="")

        def update_rules(completed: int, total: int, current: str | None) -> None:
            progress.update(
                task,
                description=description,
                total=total,
                completed=completed,
                counts=f"[{completed}/{total}] {current or ''}".rstrip(),
                refresh=True,
            )

        yield update_rules
