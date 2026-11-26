"""The interfaces of the external dependencies that the workflows of smog-rs need. An adapter implements each.

Every method raises `smog.ports.DependencyError`, and nothing else, when its tool fails or answers something that
cannot be read."""

from abc import ABC, abstractmethod

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.lints import Switches
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Crate, Rust


class RustCode(ABC):
    @abstractmethod
    def code(self, codebase: Codebase, build_settings: BuildSettings, manifest_path: CodebasePath) -> Rust:
        """The workspace of the manifest, read with the build settings: the crates, what the code means, how the
        code is written, the switched-off checks, the tests, and the source of each function. Without lint levels."""


class LintLevels(ABC):
    @abstractmethod
    def lint_levels(self, codebase: Codebase, manifest_path: CodebasePath) -> Switches:
        """What the manifests of the workspace set lints to."""


class Mutations(ABC):
    @abstractmethod
    def mutants(self, codebase: Codebase, crate: Crate, build_settings: BuildSettings) -> Mutants:
        """The mutants tried and caught in the crate."""
