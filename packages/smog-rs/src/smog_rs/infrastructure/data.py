"""The adapters smog-rs uses, and what a smog script reads of a codebase with them."""

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.cargo_mutants import CargoMutants
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.adapters.tree_sitter_toml import TreeSitterToml
from smog_rs.application.workflows import ReadMutants, ReadRust
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Crate, Rust

RUST_ANALYZER = RustAnalyzer()
"""One for the whole run: it gives each git revision that it reads a build folder of its own."""
TREE_SITTER_TOML = TreeSitterToml()
CARGO_MUTANTS = CargoMutants()

_DEFAULT = BuildSettings()


def rust(codebase: Codebase, build_settings: BuildSettings = _DEFAULT, manifest_path: str = "Cargo.toml") -> Rust:
    """The `Rust` of the whole workspace of the manifest, read with the build settings. `rust(codebase)` reads
    without `cfg(test)`, `rust(codebase, BuildSettings(set_test=True))` with it."""
    return ReadRust(RUST_ANALYZER, TREE_SITTER_TOML)(codebase, build_settings, CodebasePath(manifest_path))


def cargo_mutants(codebase: Codebase, crate: Crate, build_settings: BuildSettings = _DEFAULT) -> Mutants:
    """The `Mutants` of the crate: how many mutants were tried and caught."""
    return ReadMutants(CARGO_MUTANTS)(codebase, crate, build_settings)
