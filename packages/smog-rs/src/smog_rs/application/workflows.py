"""The workflows of smog-rs. Each is an object: it receives its ports when it is created, and is then called with
domain models only."""

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Crate, Rust
from smog_rs.ports import LintLevels, Mutations, RustCode


class ReadRust:
    def __init__(self, rust_code: RustCode, lint_levels: LintLevels):
        self._rust_code = rust_code
        self._lint_levels = lint_levels

    def __call__(self, codebase: Codebase, build_settings: BuildSettings, manifest_path: CodebasePath) -> Rust:
        """The workspace of the manifest, read with the build settings: the code with the lint levels. The first
        call for a codebase, build settings and manifest path reads it and keeps it on the codebase; every later
        call returns what was kept."""

        def read() -> Rust:
            code = self._rust_code.code(codebase, build_settings, manifest_path)
            return code.with_switches(self._lint_levels.lint_levels(codebase, manifest_path))

        return codebase.data((ReadRust, build_settings, manifest_path), read)


class ReadMutants:
    def __init__(self, mutations: Mutations):
        self._mutations = mutations

    def __call__(self, codebase: Codebase, crate: Crate, build_settings: BuildSettings) -> Mutants:
        """How many mutants of the crate were tried and caught. The first call for a codebase, crate and build
        settings runs mutation testing and keeps the result on the codebase; every later call returns what was
        kept."""
        return codebase.data(
            (ReadMutants, crate, build_settings), lambda: self._mutations.mutants(codebase, crate, build_settings)
        )
