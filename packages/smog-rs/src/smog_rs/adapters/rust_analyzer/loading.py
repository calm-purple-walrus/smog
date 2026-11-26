"""Loading a cargo workspace into rust-analyzer, with the build settings."""

import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import rust_analyzer as ra

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.adapters.cargo_command import (
    CargoError,
    Workspace,
    run,
    said,
    unstable_arguments,
    workspace,
)
from smog_rs.domain.build_settings import BuildSettings

_CARGO = "CARGO"
"""The environment variable by which cargo tells what it starts where it is."""


_BUILD_FOLDER = "CARGO_TARGET_DIR"
"""The environment variable that tells cargo where to build."""


class RustAnalyzerError(DependencyError):
    """rust-analyzer could not read a workspace, or read something that makes no `Rust`."""


class BuildFolders:
    """Where the cargo that rust-analyzer runs builds the build scripts and the procedural macros. The folders
    are kept between runs of Smog, so that a run builds only what changed since the last one. They are in
    `target/smog-rs` of the workspace, in the user's folder:

    - A codebase that is a folder builds in `target/smog-rs/folder` of its workspace.
    - A codebase that is a git revision has its files in a temporary folder that is new in every run. It builds
      in `target/smog-rs/revision-<number>` of the same workspace in the user's repository, with a number of its
      own among the revisions of this run: cargo takes two copies of a workspace in one build folder for one.

    `target/smog-rs` holds a `.gitignore` that lists everything in it, so that none of it is a file of the
    codebase."""

    def __init__(self) -> None:
        self._revisions: dict[tuple[Path, Path], Path] = {}

    def of(self, codebase: Codebase, found: Workspace) -> Path:
        """The build folder for the workspace `found` of the codebase. Its parent is there afterwards."""
        try:
            if codebase.repository is None:
                home = found.root / "target" / "smog-rs"
                build_folder = home / "folder"
            else:
                # The folder of the same workspace in the repository that the revision was exported from.
                inside = os.path.relpath(found.root, found.codebase)
                home = Path(os.path.normpath(Path(codebase.repository).resolve() / inside)) / "target" / "smog-rs"
                number = len([key for key in self._revisions if key[0] == home]) + 1
                build_folder = self._revisions.setdefault((home, found.root), home / f"revision-{number}")
            home.mkdir(parents=True, exist_ok=True)
            (home / ".gitignore").write_text("*\n")
        except OSError as error:
            raise RustAnalyzerError(f"no build folder could be made in {found.root}: {error}") from error
        return build_folder


@dataclass(frozen=True)
class Loaded:
    """A workspace as rust-analyzer loaded it."""

    workspace: Workspace
    cargo: ra.CargoWorkspace
    """The packages and what cargo builds of each."""
    database: ra.RootDatabase
    files: ra.Vfs
    semantics: ra.SemanticsRootDatabase
    server: ra.ProcMacroClient
    """The program that expands procedural macros. It runs for as long as this object is used."""
    code: ra.SemanticsImpl
    """What the code means. It is lent by `semantics`."""
    build_settings: BuildSettings


def load(
    codebase: Codebase, build_settings: BuildSettings, manifest_path: CodebasePath, build_folders: BuildFolders
) -> Loaded:
    """The workspace of the manifest, loaded with the build settings. cargo builds the build scripts and the
    procedural macros into the folder that `build_folders` has for the workspace."""
    environment = build_settings.extra_env
    unstable = unstable_arguments(build_settings.extra_args)
    found = workspace(codebase, manifest_path, *unstable, extra_env=environment)
    build_folder = build_folders.of(codebase, found)
    _require_lock_file(found, build_settings, build_folder)
    toolchain = _toolchain(found, build_settings)
    # Like every adapter, rust-analyzer runs the toolchain that the folder picks, also when Smog itself was
    # started by cargo: here the one the sysroot is of.
    # cargo keeps what it knows of the compiler in the build folder it is told, not in `target` of the workspace.
    for_cargo = {_CARGO: None, "RUSTUP_TOOLCHAIN": str(toolchain), **environment, _BUILD_FOLDER: str(build_folder)}
    config = ra.CargoConfig.default()
    config.sysroot = ra.RustLibSource.Path(_absolute(toolchain))
    config.set_test = build_settings.set_test
    config.all_targets = build_settings.set_test
    config.features = _features(build_settings)
    config.target = build_settings.target
    enabled = [_option(option) for option in sorted(build_settings.cfg_overrides)]
    config.cfg_overrides = ra.CfgOverrides(ra.CfgDiff.new(enabled, []), {})
    config.extra_env = for_cargo
    config.extra_args = list(build_settings.extra_args)
    config.target_dir_config = ra.TargetDirectoryConfig.Directory(str(build_folder))
    try:
        with _without_the_cargo_that_started_this_program():
            return _loaded(found, build_settings, config, for_cargo, toolchain)
    except RuntimeError as error:
        raise RustAnalyzerError(f"rust-analyzer could not load the workspace of {found.manifest}: {error}") from error


@contextmanager
def _without_the_cargo_that_started_this_program() -> Generator[None]:
    """rust-analyzer runs the cargo that the variable `CARGO` of this program names, which cargo sets for what it
    starts, whatever environment it is told to give cargo. Without the variable it asks rustup."""
    started_by = os.environ.pop(_CARGO, None)
    try:
        yield
    finally:
        if started_by is not None:
            os.environ[_CARGO] = started_by


def _loaded(
    found: Workspace,
    build_settings: BuildSettings,
    config: ra.CargoConfig,
    for_cargo: dict[str, str | None],
    toolchain: Path,
) -> Loaded:
    manifest = ra.ProjectManifest.from_manifest_file(_absolute(found.manifest))
    project = ra.ProjectWorkspace.load(manifest, config, _unheard)
    cargo = project.kind.as_Cargo()
    if cargo is None:
        raise RustAnalyzerError(f"{found.manifest} is not the manifest of a cargo workspace")
    if cargo.error is not None:
        raise RustAnalyzerError(f"cargo could not resolve the dependencies of {found.manifest}: {cargo.error}")
    sysroot = project.sysroot
    if sysroot.is_rust_lib_src_empty():
        missing = sysroot.error() or "it has no source, which the rustup component `rust-src` holds"
        raise RustAnalyzerError(f"the standard library of the toolchain {toolchain} could not be read: {missing}")
    scripts = project.run_build_scripts(config, _unheard)
    failed = scripts.error()
    if failed is not None:
        raise RustAnalyzerError(
            f"the build scripts and procedural macros of {found.manifest} could not be built: {failed}"
        )
    project.set_build_scripts(scripts)
    own = ra.LoadCargoConfig(False, ra.ProcMacroServerChoice.Sysroot(), False, 1, 1)
    database, files, server = ra.load_workspace(project, for_cargo, own)
    if server is None:
        raise RustAnalyzerError(f"the toolchain {toolchain} could not start its server for procedural macros")
    semantics = ra.SemanticsRootDatabase.new(database)
    return Loaded(found, cargo.cargo, database, files, semantics, server, semantics.deref(), build_settings)


def _require_lock_file(found: Workspace, build_settings: BuildSettings, build_folder: Path) -> None:
    """An error unless the lock file of the workspace is there and up to date: cargo would write it otherwise.
    rust-analyzer itself reads on with a copy of an outdated lock file, and with another choice of dependencies
    than the one a build is locked to."""
    resolved = ("metadata", "--locked", "--format-version=1", "--color=never", "--manifest-path", str(found.manifest))
    unstable = unstable_arguments(build_settings.extra_args)
    result = run(
        found.manifest.parent,
        "cargo",
        *resolved,
        *unstable,
        extra_env=build_settings.extra_env,
        own_env={_BUILD_FOLDER: str(build_folder)},
    )
    if result.returncode != 0:
        raise CargoError(f"cargo could not resolve the dependencies of {found.manifest}: {said(result)}")


def _toolchain(found: Workspace, build_settings: BuildSettings) -> Path:
    """The folder of the toolchain whose standard library is read: the one the build settings name, or the one
    rustup picks for the folder of the manifest. rustup installs none for the question."""
    if build_settings.sysroot != "discover":
        return Path(build_settings.sysroot)
    asked = run(
        found.manifest.parent,
        "rustc",
        "--print",
        "sysroot",
        extra_env=build_settings.extra_env,
        own_env={"RUSTUP_AUTO_INSTALL": "0"},
    )
    if asked.returncode != 0:
        raise CargoError(f"the toolchain for {found.manifest.parent} could not be found: {said(asked)}")
    return Path(os.fsdecode(asked.stdout).strip())


def _absolute(path: Path) -> ra.AbsPathBuf:
    try:
        return ra.AbsPathBuf.try_from_str(str(path))
    except RuntimeError as error:
        raise RustAnalyzerError(f"{path} is no path from the root of the file system: {error}") from error


def _features(build_settings: BuildSettings) -> ra.CargoFeatures:
    if build_settings.features == "all":
        return ra.CargoFeatures.All()
    return ra.CargoFeatures.Selected(sorted(build_settings.features), build_settings.no_default_features)


def _option(option: str) -> ra.CfgAtom:
    """A configuration option as `--cfg` takes it: a name, or a name with a value in quotes."""
    name, has_value, value = option.partition("=")
    if not has_value:
        return ra.CfgAtom.Flag(ra.Symbol.intern(name))
    if len(value) < 2 or not value.startswith('"') or not value.endswith('"'):
        raise RustAnalyzerError(f"the configuration option {option} must be a name, or a name with a value in quotes")
    return ra.CfgAtom.KeyValue(ra.Symbol.intern(name), ra.Symbol.intern(value[1:-1]))


def _unheard(_: str) -> None:
    """What rust-analyzer says about its progress is not shown."""
