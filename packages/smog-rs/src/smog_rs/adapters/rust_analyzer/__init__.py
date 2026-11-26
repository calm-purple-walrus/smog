import rust_analyzer as ra

from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer.loading import BuildFolders, RustAnalyzerError, load
from smog_rs.adapters.rust_analyzer.reading import Reading
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.rust import Rust
from smog_rs.ports import RustCode


class RustAnalyzer(RustCode):
    """Reads a Cargo workspace with rust-analyzer and the selected build settings.

    Modules contain their active written declarations in source order. Trait and extern functions can have no
    body. Derived implementations are recorded separately. Functions retain their parameter patterns, resolved
    types, and written statements and expressions, with available macro expansions attached to the invocation.
    Each file supplies its written text, tokens, comments, paths, cfg-disabled ranges, and lint suppressions.

    Build settings: it reads with `debug_assertions` off, sets `cfg(rust_analyzer)` for every local crate, and
    applies every build setting. The toolchain is the one rustup picks for the folder of the manifest, or the one
    that `sysroot` names: its standard library is read, and its cargo describes the workspace and builds the
    build scripts and the procedural macros.

    cargo builds the build scripts and the procedural macros into a folder that is kept between runs, so that a
    run builds only what changed: see `BuildFolders`. The lock file of the workspace must be there and up to date.

    Reading is an error if the workspace cannot be loaded, if a file cannot be parsed, or if what was read makes
    no `Rust`."""

    def __init__(self) -> None:
        self._build_folders = BuildFolders()

    def code(self, codebase: Codebase, build_settings: BuildSettings, manifest_path: CodebasePath) -> Rust:
        try:
            loaded = load(codebase, build_settings, manifest_path, self._build_folders)
            return Reading(loaded).read()
        except (RuntimeError, ra.PanicException) as error:
            raise RustAnalyzerError(
                f"rust-analyzer could not read the workspace of {manifest_path}: {error}"
            ) from error
        except DomainError as error:
            raise RustAnalyzerError(
                f"what rust-analyzer read of the workspace of {manifest_path} makes no Rust: {error}"
            ) from error
