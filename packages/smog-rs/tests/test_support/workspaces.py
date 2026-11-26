"""Rust workspaces in a folder, made for a test of an adapter, and stand-ins for the tools the adapters run."""

import os
import shutil
import subprocess
from pathlib import Path

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.domain.places import Place

FIXTURES = Path(__file__).parent.parent / "fixtures"
"""The folder of the workspaces that the tests keep as files."""

MANIFEST = '[package]\nname = "app"\nversion = "0.1.0"\nedition = "2024"\n'
"""The manifest of a package `app` that depends on nothing."""


def write(folder: Path, files: dict[str, str]) -> None:
    for path, text in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text)


def workspace(folder: Path, files: dict[str, str], manifest: str = "Cargo.toml") -> Codebase:
    """The codebase that is `folder`, with `files` and the lock file that cargo writes for its manifest."""
    write(folder, files)
    subprocess.run(
        ["cargo", "generate-lockfile", "--manifest-path", str(folder / manifest)], check=True, capture_output=True
    )
    return folder_codebase(folder)


def package(folder: Path, files: dict[str, str]) -> Codebase:
    """The codebase that is `folder`, with the package `app` that has `files`."""
    return workspace(folder, {"Cargo.toml": MANIFEST, **files})


def fixture(name: str, folder: Path) -> Codebase:
    """The codebase that is a copy of the workspace `name` of the fixtures, in the new folder `folder`. A folder
    is given as the disk spells it, without symbolic links."""
    shutil.copytree(FIXTURES / name, folder)
    return folder_codebase(folder.resolve())


def at(codebase: Codebase, file: str, text: str, inside: str = "") -> Place:
    """Where `text` is written in the file: the only place, or the only one inside the first `inside`. The place
    is read from the file as the compiler counts: lines and columns from 1, a column in characters."""
    written = Path(codebase.folder, file).read_text()
    within = written.index(inside) if inside else 0
    assert written.count(text, within, within + len(inside) if inside else len(written)) == 1, (text, inside)
    before = written[: written.index(text, within)]
    return Place(CodebasePath(file), before.count("\n") + 1, len(before) - (before.rfind("\n") + 1) + 1)


def folder_codebase(folder: Path) -> Codebase:
    """The codebase that is `folder`."""
    return Codebase(folder)


BUILD_FOLDERS = ("target", "smog-rs")
"""The one folder that Smog writes into a workspace: `target/smog-rs`, where the cargo of its adapters builds."""


def content(folder: Path) -> dict[str, bytes]:
    """Every file below `folder`, with what it holds, but for the build folders of Smog: a read may add these to a
    workspace, and nothing else."""
    files = [file.relative_to(folder) for file in sorted(folder.rglob("*")) if file.is_file()]
    kept = [file for file in files if BUILD_FOLDERS not in zip(file.parts, file.parts[1:], strict=False)]
    return {str(file): (folder / file).read_bytes() for file in kept}


def tools(folder: Path, *real: str, **stand_ins: str) -> str:
    """A `PATH` with the `real` tools of the machine and nothing else, and with a shell script for each of
    `stand_ins`, named with `_` for `-`."""
    folder.mkdir()
    for name in real:
        found = shutil.which(name)
        assert found is not None
        (folder / name).symlink_to(found)
    for name, script in stand_ins.items():
        tool = folder / name.replace("_", "-")
        tool.write_text(f"#!/bin/sh\n{script}\n")
        tool.chmod(0o755)
    return os.pathsep.join([str(folder), "/usr/bin", "/bin"])
