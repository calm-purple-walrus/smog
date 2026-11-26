"""How `RustAnalyzer` applies the build settings, and where it lets cargo write."""

import subprocess
from pathlib import Path
from typing import Protocol

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.rust import Rust
from tests.test_support.reads import function_at
from tests.test_support.rust import DEFAULT, LIB, WITH_TESTS
from tests.test_support.workspaces import FIXTURES, MANIFEST, content, package, workspace, write

CONDITIONS = "geometry::conditions"


class Names(Protocol):
    def __call__(self, codebase: Codebase, build_settings: BuildSettings = DEFAULT) -> set[str]: ...


@pytest.fixture
def names(rust_analyzer: RustAnalyzer) -> Names:
    def read(codebase: Codebase, build_settings: BuildSettings = DEFAULT) -> set[str]:
        """The names of the functions of the codebase."""
        rust = rust_analyzer.code(codebase, build_settings, CodebasePath("Cargo.toml"))
        return {function.name for function in rust.functions}

    return read


def conditional(rust: Rust) -> set[str]:
    """The functions of the module `conditions` of the workshop, which has one under each kind of condition."""
    [module] = [module for module in rust.modules if module.path == CONDITIONS]
    return {function.name for function in module.functions}


def test_code_is_read_as_cargo_build_compiles_it_but_without_debug_assertions(read: Rust) -> None:
    # Neither `cfg(test)`, `cfg(debug_assertions)`, the feature `extra`, another target, nor an unknown option.
    assert conditional(read) == {
        "always",
        "never_in_tests",
        "for_rust_analyzer",  # cfg(rust_analyzer)
        "with_the_build_script",  # a `cfg` that the build script of the crate sets
        "with_the_default_feature",
        "counted",
    }


def test_set_test_sets_cfg_test_for_the_crates_of_the_workspace(tested: Rust) -> None:
    assert conditional(tested) == {
        "always",
        "only_in_tests",
        "for_rust_analyzer",
        "with_the_build_script",
        "with_the_default_feature",
        "counted",
        "a_test_outside_a_test_module",
    }
    assert function_at(tested, "geometry::conditions::tests::counts").tests


FEATURES = '\n[features]\ndefault = ["usual"]\nusual = []\nextra = []\nmore = []\n'
BY_FEATURE = "".join(
    f'#[cfg(feature = "{name}")]\npub fn {name}() -> u32 {{ 1 }}\n' for name in ("usual", "extra", "more")
)


@pytest.mark.parametrize(
    ("build_settings", "compiled"),
    [
        (BuildSettings(), {"usual"}),
        (BuildSettings(features=frozenset({"extra"})), {"usual", "extra"}),
        (BuildSettings(features=frozenset({"extra", "more"})), {"usual", "extra", "more"}),
        (BuildSettings(features="all"), {"usual", "extra", "more"}),
        (BuildSettings(no_default_features=True), set[str]()),
        (BuildSettings(features=frozenset({"more"}), no_default_features=True), {"more"}),
    ],
)
def test_the_features_of_the_build_settings_are_switched_on(
    tmp_path: Path, names: Names, build_settings: BuildSettings, compiled: set[str]
) -> None:
    code = workspace(tmp_path, {"Cargo.toml": MANIFEST + FEATURES, LIB: BY_FEATURE})
    assert names(code, build_settings) == compiled


def test_the_target_of_the_build_settings_is_read(tmp_path: Path, names: Names) -> None:
    source = '#[cfg(target_arch = "wasm32")]\npub fn wasm() -> u32 { 1 }\n#[cfg(not(target_arch = "wasm32"))]\npub fn other() -> u32 { 1 }\n'
    code = package(tmp_path, {LIB: source})
    assert names(code) == {"other"}
    assert names(code, BuildSettings(target="wasm32-unknown-unknown")) == {"wasm"}


SPECIAL = "#[cfg(special)]\npub fn special() -> u32 { 1 }\npub fn usual() -> u32 { 1 }\n"


def test_the_configuration_options_of_the_build_settings_are_set(tmp_path: Path, names: Names) -> None:
    source = SPECIAL + '#[cfg(other = "value")]\npub fn other() -> u32 { 1 }\n'
    code = package(tmp_path, {LIB: source})
    assert names(code) == {"usual"}
    overrides = BuildSettings(cfg_overrides=frozenset({"special", 'other="value"'}))
    assert names(code, overrides) == {"usual", "special", "other"}


def test_debug_assertions_are_off_unless_the_build_settings_set_them(tmp_path: Path, names: Names) -> None:
    source = "#[cfg(debug_assertions)]\npub fn checked() -> u32 { 1 }\npub fn usual() -> u32 { 1 }\n"
    code = package(tmp_path, {LIB: source})
    assert names(code) == {"usual"}
    assert names(code, BuildSettings(set_test=True)) == {"usual"}
    assert names(code, BuildSettings(cfg_overrides=frozenset({"debug_assertions"}))) == {"usual", "checked"}


def test_the_environment_of_the_build_settings_is_cargos(
    tmp_path: Path, names: Names, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = package(tmp_path, {LIB: SPECIAL})
    assert names(code) == {"usual"}
    assert names(code, BuildSettings(extra_env={"RUSTFLAGS": "--cfg special"})) == {"usual", "special"}
    monkeypatch.setenv("RUSTFLAGS", "--cfg special")
    assert names(code) == {"usual", "special"}
    assert names(code, BuildSettings(extra_env={"RUSTFLAGS": None})) == {"usual"}


SEASONED = (
    "fn main() {\n"
    '    println!("cargo::rerun-if-env-changed=SEASONED");\n'
    '    println!("cargo::rustc-check-cfg=cfg(seasoned)");\n'
    '    if std::env::var_os("SEASONED").is_some() {\n'
    '        println!("cargo::rustc-cfg=seasoned");\n'
    "    }\n"
    "}\n"
)
BY_BUILD_SCRIPT = "#[cfg(seasoned)]\npub fn seasoned() -> u32 { 1 }\npub fn usual() -> u32 { 1 }\n"


def test_the_build_scripts_run_with_the_environment_and_the_extra_arguments(tmp_path: Path, names: Names) -> None:
    code = package(tmp_path, {LIB: BY_BUILD_SCRIPT, "build.rs": SEASONED})
    assert names(code) == {"usual", "main"}
    assert names(code, BuildSettings(extra_env={"SEASONED": "1"})) == {"usual", "main", "seasoned"}
    by_argument = BuildSettings(extra_args=("--config", 'env.SEASONED="1"'))
    assert names(code, by_argument) == {"usual", "main", "seasoned"}


def test_cargo_metadata_gets_the_unstable_options_of_the_extra_arguments(tmp_path: Path, names: Names) -> None:
    code = package(tmp_path, {LIB: "pub fn one() -> u32 { 1 }\n"})
    write(tmp_path, {"Cargo.toml": 'cargo-features = ["test-dummy-unstable"]\n' + MANIFEST})
    with pytest.raises(DependencyError, match="test-dummy-unstable"):
        names(code)
    unstable = BuildSettings(extra_env={"RUSTC_BOOTSTRAP": "1"}, extra_args=("-Z", "unstable-options"))
    assert names(code, unstable) == {"one"}


def sysroot() -> Path:
    asked = subprocess.run(["rustc", "--print", "sysroot"], check=True, capture_output=True, text=True)
    return Path(asked.stdout.strip())


def test_the_toolchain_is_that_of_the_sysroot_of_the_build_settings(tmp_path: Path, names: Names) -> None:
    code = package(tmp_path / "code", {LIB: "pub fn text() -> String { String::new() }\n"})
    rust = RustAnalyzer().code(code, BuildSettings(sysroot=sysroot()), CodebasePath("Cargo.toml"))
    returned = function_at(rust, "app::text").returns
    assert returned is not None and returned.path == "alloc::string::String"
    with pytest.raises(DependencyError, match="no-toolchain"):
        names(code, BuildSettings(sysroot=tmp_path / "no-toolchain"))


def test_a_toolchain_without_the_source_of_the_standard_library_is_an_error(tmp_path: Path, names: Names) -> None:
    code = package(tmp_path / "code", {LIB: "pub fn one() -> u32 { 1 }\n"})
    (tmp_path / "toolchain").mkdir()
    (tmp_path / "toolchain/bin").symlink_to(sysroot() / "bin")
    with pytest.raises(DependencyError, match="standard library"):
        names(code, BuildSettings(sysroot=tmp_path / "toolchain"))


def test_the_toolchain_is_the_one_of_the_folder_also_when_cargo_started_smog(
    tmp_path: Path, names: Names, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = package(tmp_path, {LIB: "pub fn one() -> u32 { 1 }\n"})
    monkeypatch.setenv("CARGO", str(tmp_path / "another-cargo"))
    monkeypatch.setenv("RUSTUP_TOOLCHAIN", "another-toolchain")
    assert names(code) == {"one"}
    with pytest.raises(DependencyError, match="another-toolchain"):
        names(code, BuildSettings(extra_env={"RUSTUP_TOOLCHAIN": "another-toolchain"}))


def test_reading_leaves_the_codebase_as_it_was(workshop: Codebase, read: Rust, tested: Rust) -> None:
    assert read.functions and tested.functions
    assert content(Path(workshop.folder)) == content(FIXTURES / "workshop")


def test_reading_writes_nothing_where_the_environment_names_a_target_folder(
    tmp_path: Path, names: Names, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = package(tmp_path, {LIB: BY_BUILD_SCRIPT, "build.rs": SEASONED})
    before = content(tmp_path)
    monkeypatch.setenv("CARGO_TARGET_DIR", str(tmp_path / "target"))
    monkeypatch.setenv("CARGO_BUILD_TARGET_DIR", str(tmp_path / "target"))
    assert names(code, WITH_TESTS)
    assert content(tmp_path) == before
