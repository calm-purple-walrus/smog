"""Running cargo and the tools that cargo runs, for every adapter that needs it."""

import json
import os
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.domain.build_settings import BuildSettings

_TOOLCHAIN_VARIABLES = ("CARGO", "RUSTUP_TOOLCHAIN")
"""The environment variables by which cargo and rustup tell a program they start which cargo and which toolchain
started it. A cargo that inherits them uses that toolchain, whatever the folder it runs in pins."""


class CargoError(DependencyError):
    """cargo, or a tool that cargo runs, could not run, failed or printed something that cannot be read."""


def run(
    folder: Path,
    program: str,
    *arguments: str,
    extra_env: Mapping[str, str | None] | None = None,
    own_env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Runs `program`, cargo or one of its tools, in `folder` to its end. The caller judges the exit code.

    The folder alone decides which toolchain runs: rustup picks the one that the folder's `rust-toolchain.toml`
    names, or the machine's default, also when Smog itself was started by cargo. The environment is the caller's,
    changed by `extra_env`, the environment variables of the build settings, where None unsets one, and then by
    `own_env`, which the adapter itself needs."""
    environment = {name: value for name, value in os.environ.items() if name not in _TOOLCHAIN_VARIABLES}
    for name, value in (extra_env or {}).items():
        if value is None:
            environment.pop(name, None)
        else:
            environment[name] = value
    environment.update(own_env or {})
    try:
        return subprocess.run([program, *arguments], cwd=folder, env=environment, capture_output=True, check=False)
    except (OSError, ValueError) as error:
        # A ValueError is an argument no command can take, such as one with a NUL.
        raise CargoError(f"{program} could not run in {folder}: {error}") from error


def said(result: subprocess.CompletedProcess[bytes]) -> str:
    """What a program that failed says about it."""
    return result.stderr.decode(errors="replace").strip() or f"exit code {result.returncode}"


def feature_arguments(build_settings: BuildSettings) -> tuple[str, ...]:
    """The arguments by which cargo, and a tool that takes cargo's, switches features on and off."""
    if build_settings.features == "all":
        return ("--all-features",)
    named = ("--features", ",".join(build_settings.features)) if build_settings.features else ()
    return (*named, *(("--no-default-features",) if build_settings.no_default_features else ()))


def unstable_arguments(arguments: tuple[str, ...]) -> tuple[str, ...]:
    """Each `-Z` given as its own argument, with the argument after it: what `cargo metadata` takes of the extra
    arguments of the build settings."""
    return tuple(
        each for at, argument in enumerate(arguments[:-1]) if argument == "-Z" for each in arguments[at : at + 2]
    )


@dataclass(frozen=True)
class Workspace:
    """The workspace of a manifest of a codebase, as cargo sees it."""

    codebase: Path
    """The codebase's folder, without symbolic links."""
    manifest: Path
    """The manifest the workspace was asked for: its own, or that of one of its members."""
    root: Path
    """The folder of the workspace. cargo runs the compiler there, which names files from it."""
    members: Mapping[str, Path]
    """The manifest of each member, by the name of its package."""

    def in_codebase(self, file: str | Path) -> CodebasePath | None:
        """The path, in the codebase, of a file that cargo or the compiler names, from the folder of the workspace
        or in full. None for a file outside the codebase's folder."""
        full = Path(os.path.normpath(self.root / file))
        return CodebasePath(full.relative_to(self.codebase)) if full.is_relative_to(self.codebase) else None


def workspace(
    codebase: Codebase,
    manifest_path: CodebasePath,
    *arguments: str,
    extra_env: Mapping[str, str | None] | None = None,
) -> Workspace:
    """The workspace of the manifest at `manifest_path` of the codebase, asked of `cargo metadata --no-deps`, which
    reads the manifests only: it resolves no dependencies, needs no network and writes no lock file. `arguments`
    are further arguments for cargo."""
    try:
        folder = Path(codebase.folder).resolve(strict=True)
    except (OSError, ValueError) as error:
        # A ValueError is a path no file system can hold, such as one with a NUL.
        raise CargoError(f"the folder {codebase.folder} could not be read: {error}") from error
    manifest = folder / manifest_path
    described = ("metadata", "--no-deps", "--format-version=1", "--color=never", "--manifest-path", str(manifest))
    result = run(manifest.parent, "cargo", *described, *arguments, extra_env=extra_env)
    if result.returncode != 0:
        raise CargoError(f"cargo could not read the workspace of {manifest}: {said(result)}")
    try:
        described: object = json.loads(result.stdout)
    except ValueError as error:
        raise CargoError(
            f"cargo described the workspace of {manifest} in a way that cannot be read: {error}"
        ) from error
    packages = _field(described, "packages")
    if not isinstance(packages, list):
        raise CargoError(f"cargo described the workspace of {manifest} in a way that cannot be read: no packages")
    members = {
        _text(_field(package, "name")): Path(_text(_field(package, "manifest_path")))
        for package in cast(list[object], packages)
    }
    return Workspace(folder, manifest, Path(_text(_field(described, "workspace_root"))), members)


def _field(described: object, name: str) -> object:
    if not isinstance(described, dict) or name not in described:
        raise CargoError(f"cargo described a workspace in a way that cannot be read: `{name}` is missing")
    return cast(dict[str, object], described)[name]


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise CargoError(f"cargo described a workspace in a way that cannot be read: {value!r} is no text")
    return value
