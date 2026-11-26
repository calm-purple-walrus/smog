"""What `RustAnalyzer` cannot read."""

from pathlib import Path

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.rust import Rust
from tests.test_support.rust import DEFAULT, LIB
from tests.test_support.workspaces import MANIFEST, content, folder_codebase, package, tools, workspace, write

ONE = "pub fn one() -> u32 { 1 }\n"


def code(
    adapter: RustAnalyzer, codebase: Codebase, build_settings: BuildSettings = DEFAULT, manifest: str = "Cargo.toml"
) -> Rust:
    return adapter.code(codebase, build_settings, CodebasePath(manifest))


@pytest.mark.parametrize("manifest", ["Cargo.toml", "missing/Cargo.toml"])
def test_a_missing_manifest_is_an_error(tmp_path: Path, rust_analyzer: RustAnalyzer, manifest: str) -> None:
    with pytest.raises(DependencyError, match=r"Cargo\.toml|missing"):
        code(rust_analyzer, folder_codebase(tmp_path), manifest=manifest)


def test_a_manifest_that_cargo_cannot_read_is_an_error(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    write(tmp_path, {"Cargo.toml": "[package\n", LIB: ONE})
    with pytest.raises(DependencyError, match=r"Cargo\.toml"):
        code(rust_analyzer, folder_codebase(tmp_path))


def test_code_that_cannot_be_parsed_is_an_error_that_names_the_place(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    codebase = package(tmp_path, {LIB: "pub fn one() -> u32 { 1 }\n\npub fn broken( {\n"})
    with pytest.raises(DependencyError, match=r"src/lib\.rs:3 cannot be parsed"):
        code(rust_analyzer, codebase)


def test_a_workspace_without_an_up_to_date_lock_file_is_an_error_and_gets_none(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    write(tmp_path, {"Cargo.toml": MANIFEST, LIB: ONE})
    with pytest.raises(DependencyError, match="--locked"):
        code(rust_analyzer, folder_codebase(tmp_path))
    assert content(tmp_path).keys() == {"Cargo.toml", LIB}


def test_a_workspace_whose_dependency_is_missing_is_an_error(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    codebase = workspace(
        tmp_path,
        {
            "Cargo.toml": MANIFEST + '\n[dependencies]\nother = { path = "other" }\n',
            LIB: ONE,
            "other/Cargo.toml": MANIFEST.replace("app", "other"),
            "other/src/lib.rs": ONE,
        },
    )
    (tmp_path / "other/Cargo.toml").unlink()
    with pytest.raises(DependencyError, match="other"):
        code(rust_analyzer, codebase)


def test_a_build_script_that_fails_is_an_error_that_says_why(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    codebase = package(tmp_path, {LIB: ONE, "build.rs": 'fn main() {\n    panic!("no build today");\n}\n'})
    with pytest.raises(DependencyError, match="no build today"):
        code(rust_analyzer, codebase)


def test_a_missing_toolchain_is_an_error(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    codebase = package(tmp_path, {LIB: ONE})
    with pytest.raises(DependencyError, match="no-such-toolchain"):
        code(rust_analyzer, codebase, BuildSettings(extra_env={"RUSTUP_TOOLCHAIN": "no-such-toolchain"}))


def test_a_missing_cargo_is_an_error(
    tmp_path: Path, rust_analyzer: RustAnalyzer, monkeypatch: pytest.MonkeyPatch
) -> None:
    codebase = package(tmp_path / "code", {LIB: ONE})
    monkeypatch.setenv("PATH", tools(tmp_path / "tools"))
    with pytest.raises(DependencyError, match="cargo could not run"):
        code(rust_analyzer, codebase)


def test_a_configuration_option_that_is_no_option_is_an_error(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    codebase = package(tmp_path, {LIB: ONE})
    with pytest.raises(DependencyError, match="special=1"):
        code(rust_analyzer, codebase, BuildSettings(cfg_overrides=frozenset({"special=1"})))


def test_a_build_folder_that_cannot_be_made_is_an_error(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    codebase = package(tmp_path, {LIB: ONE})
    (tmp_path / "target").write_text("a file where the build folder would be")
    with pytest.raises(DependencyError, match="no build folder"):
        code(rust_analyzer, codebase)


def test_two_implementations_that_differ_only_in_a_const_argument_are_two_implementations(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    source = (
        "pub struct Sized<const N: usize>;\n\n"
        "impl Sized<1> {\n    pub fn size(&self) -> u32 { 1 }\n}\n\n"
        "impl Sized<2> {\n    pub fn size(&self) -> u32 { 2 }\n}\n"
    )
    rust = code(rust_analyzer, package(tmp_path, {LIB: source}))
    [sized] = rust.types
    assert [function.path for function in rust.functions] == ["<app::Sized<1>>::size", "<app::Sized<2>>::size"]
    assert [each.path for each in rust.implementations_of(sized)] == ["<app::Sized<1>>", "<app::Sized<2>>"]
    assert rust.methods_of(sized) == rust.functions
