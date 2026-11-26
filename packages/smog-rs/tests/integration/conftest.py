import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.rust import Rust
from tests.test_support.rust import DEFAULT, WITH_TESTS
from tests.test_support.workspaces import fixture


@pytest.fixture(scope="session")
def rust_analyzer() -> RustAnalyzer:
    return RustAnalyzer()


@pytest.fixture(scope="session")
def workshop(tmp_path_factory: pytest.TempPathFactory) -> Codebase:
    """The workspace `workshop`: one file of its crate `geometry` for each kind of fact."""
    return fixture("workshop", tmp_path_factory.mktemp("workshop") / "workshop")


@pytest.fixture(scope="session")
def read(rust_analyzer: RustAnalyzer, workshop: Codebase) -> Rust:
    """The workshop, read as `cargo build` builds it."""
    return rust_analyzer.code(workshop, DEFAULT, CodebasePath("Cargo.toml"))


@pytest.fixture(scope="session")
def tested(rust_analyzer: RustAnalyzer, workshop: Codebase) -> Rust:
    """The workshop, read with `cfg(test)`."""
    return rust_analyzer.code(workshop, WITH_TESTS, CodebasePath("Cargo.toml"))
