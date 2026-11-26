"""Codebases that hold what a test gave them, and the functions a smog script reads a codebase with. These stand in
for those that smog and smog-rs export, which read a folder with their adapters."""

from collections.abc import Iterable, Mapping
from pathlib import PurePath

from smog.domain.codebase import Codebase
from smog.domain.files import Files
from smog.domain.history import History
from smog.domain.pull_requests import PullRequest
from smog.domain.targets import File
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Crate, Rust
from tests.test_support.rust import DEFAULT, WITH_TESTS


def codebase(
    rust: Rust | None = None,
    with_tests: Rust | None = None,
    files: Iterable[File] = (),
    mutants: Mapping[str, Mutants] | None = None,
    history: History | None = None,
) -> Codebase:
    """A codebase with `files`, with `rust` as its Rust read with the default build settings and `with_tests` as
    the one read with `cfg(test)` set, and with the mutants of each crate, by the name of the crate."""
    code = Codebase(PurePath("/code"))
    code.data(Files, lambda: Files(files))
    code.data((Rust, DEFAULT), lambda: rust or Rust(crates=()))
    code.data((Rust, WITH_TESTS), lambda: with_tests or Rust(crates=()))
    code.data(Mutants, lambda: dict(mutants or {}))
    code.data(History, lambda: history or History([], {}))
    return code


def files(codebase: Codebase) -> Files:
    return codebase.data(Files, lambda: Files(()))


def history(codebase: Codebase) -> History:
    return codebase.data(History, lambda: History([], {}))


def pull_requests(codebase: Codebase) -> list[PullRequest]:
    return []


def rust(codebase: Codebase, build_settings: BuildSettings = DEFAULT, manifest_path: str = "Cargo.toml") -> Rust:
    return codebase.data((Rust, build_settings), lambda: Rust(crates=()))


def cargo_mutants(codebase: Codebase, crate: Crate, build_settings: BuildSettings = DEFAULT) -> Mutants:
    return codebase.data(Mutants, dict[str, Mutants])[crate.name]
