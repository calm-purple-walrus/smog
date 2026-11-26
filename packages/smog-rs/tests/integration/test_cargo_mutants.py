from pathlib import Path

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.adapters.cargo_mutants import CargoMutants, CargoMutantsError
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Crate
from tests.test_support.rust import DEFAULT
from tests.test_support.workspaces import MANIFEST, content, folder_codebase, tools, write

CALC = """
pub fn caught() -> bool { true }
pub fn missed() -> bool { true }
pub fn caught_with_usual() -> bool { true }
pub fn caught_with_extra() -> bool { true }
pub fn caught_when_strict() -> bool { true }

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn catches() { assert!(caught()); }

    #[cfg(feature = "usual")]
    #[test]
    fn usual() { assert!(caught_with_usual()); }

    #[cfg(feature = "extra")]
    #[test]
    fn extra() { assert!(caught_with_extra()); }

    #[test]
    fn strict() { assert!(std::env::var_os("STRICT").is_none() || caught_when_strict()); }
}

#[mutants::skip]
pub fn skipped() -> bool { true }

#[::mutants::skip]
pub fn skipped_from_the_root() -> bool { true }
"""
"""Seven functions. cargo-mutants makes one mutant of each of the five that no attribute skips. The tests catch
one of them always, and one each with the feature `usual`, which is on by default, with the feature `extra`, and
with `STRICT` in the environment."""
WORKSPACE = {
    "Cargo.toml": '[workspace]\nresolver = "3"\nmembers = ["crates/*"]\n',
    "crates/calc/Cargo.toml": (
        MANIFEST.replace("app", "calc")
        + '\n[features]\ndefault = ["usual"]\nusual = []\nextra = []\n\n[dependencies]\nmutants = { path = "../mutants" }\n'
    ),
    "crates/calc/src/lib.rs": CALC,
    "crates/idle/Cargo.toml": MANIFEST.replace("app", "idle"),
    "crates/idle/src/lib.rs": "pub const NOTHING: u32 = 0;\n",
    "crates/mutants/Cargo.toml": MANIFEST.replace("app", "mutants") + "\n[lib]\nproc-macro = true\n",
    "crates/mutants/src/lib.rs": (
        "use proc_macro::TokenStream;\n\n#[proc_macro_attribute]\n"
        "pub fn skip(_: TokenStream, item: TokenStream) -> TokenStream {\n    item\n}\n"
    ),
}


def mutants(
    codebase: Codebase, name: str = "calc", build_settings: BuildSettings = DEFAULT, folder: str | None = None
) -> Mutants:
    """The mutants of the crate, whose manifest is in `folder`, or in `crates/<name>`."""
    crate = Crate(name=name, folder=CodebasePath(folder or f"crates/{name}"))
    return CargoMutants().mutants(codebase, crate, build_settings)


@pytest.fixture
def code(tmp_path: Path) -> Codebase:
    write(tmp_path, WORKSPACE)
    return folder_codebase(tmp_path)


def test_the_mutants_of_the_crate_are_tried_and_nothing_is_written_into_the_codebase(
    code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = content(tmp_path)
    monkeypatch.setenv("CARGO_MUTANTS_OUTPUT", str(tmp_path))
    assert mutants(code) == Mutants(tried=5, caught=2)
    assert content(tmp_path) == before


def test_the_features_and_the_environment_of_the_build_settings_are_used(code: Codebase) -> None:
    build_settings = BuildSettings(features=frozenset({"extra"}), extra_env={"STRICT": "1"})
    assert mutants(code, build_settings=build_settings) == Mutants(tried=5, caught=4)


def test_without_default_features_and_without_a_variable_that_the_build_settings_unset(
    code: Codebase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STRICT", "1")
    build_settings = BuildSettings(no_default_features=True, extra_env={"STRICT": None})
    assert mutants(code, build_settings=build_settings) == Mutants(tried=5, caught=1)


def test_all_features(code: Codebase) -> None:
    assert mutants(code, build_settings=BuildSettings(features="all")) == Mutants(tried=5, caught=3)


def test_a_crate_with_nothing_to_mutate_has_no_mutants(code: Codebase) -> None:
    assert mutants(code, "idle") == Mutants(tried=0, caught=0)


def test_an_alias_of_the_cargo_configuration_does_not_stand_for_cargo_mutants(code: Codebase, tmp_path: Path) -> None:
    write(tmp_path, {".cargo/config.toml": '[alias]\nmutants = "check"\n'})
    assert mutants(code, "idle") == Mutants(tried=0, caught=0)


def test_the_workspace_is_the_one_of_the_manifest_in_the_folder_of_the_crate(tmp_path: Path) -> None:
    write(tmp_path / "rust", WORKSPACE)
    assert mutants(folder_codebase(tmp_path), "idle", folder="rust/crates/idle") == Mutants(tried=0, caught=0)


def test_a_codebase_whose_folder_is_relative_is_read(
    code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert mutants(Codebase(Path()), "idle") == Mutants(tried=0, caught=0)


def test_tests_that_fail_before_any_mutant_are_an_error_that_says_so(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "Cargo.toml": MANIFEST,
            "src/lib.rs": 'pub fn one() -> bool { true }\n#[test]\nfn fails() { panic!("always"); }\n',
        },
    )
    with pytest.raises(CargoMutantsError, match="always"):
        mutants(folder_codebase(tmp_path), "app", folder=".")


def test_code_that_does_not_compile_is_an_error_that_says_why_without_colours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, {"Cargo.toml": MANIFEST, "src/lib.rs": "pub fn broken() -> u32 { missing }\n"})
    monkeypatch.setenv("CARGO_TERM_COLOR", "always")
    with pytest.raises(CargoMutantsError, match="cannot find value `missing`") as raised:
        mutants(folder_codebase(tmp_path), "app", folder=".")
    assert "\x1b" not in str(raised.value)


def test_a_missing_manifest_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(DependencyError, match=r"Cargo\.toml"):
        mutants(folder_codebase(tmp_path), "app", folder=".")


def test_a_missing_cargo_mutants_is_an_error(code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", tools(tmp_path / "tools", "cargo"))
    with pytest.raises(DependencyError, match="cargo-mutants could not run"):
        mutants(code)


REPORTS = 'while [ "$1" != --output ]; do shift; done; mkdir "$2/mutants.out"; echo \'{}\' > "$2/mutants.out/outcomes.json"; exit {}'
"""A stand-in for cargo-mutants that writes a report and exits with a code."""


def stand_in(folder: Path, monkeypatch: pytest.MonkeyPatch, report: str, code: int) -> None:
    script = REPORTS.replace("{}", report, 1).replace("{}", str(code))
    monkeypatch.setenv("PATH", tools(folder / "tools", "cargo", cargo_mutants=script))


@pytest.mark.parametrize("exit_code", [0, 2, 3])
def test_a_run_that_ends_with_a_result_is_read_from_its_report(
    code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    stand_in(tmp_path, monkeypatch, '{"caught": 4, "missed": 2, "timeout": 1, "unviable": 3}', exit_code)
    assert mutants(code) == Mutants(tried=6, caught=4)


@pytest.mark.parametrize("exit_code", [1, 4, 70])
def test_a_run_that_ends_without_a_result_is_an_error(
    code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    stand_in(tmp_path, monkeypatch, '{"caught": 4, "missed": 2}', exit_code)
    with pytest.raises(CargoMutantsError, match=f"failed for calc, .*: exit code {exit_code}"):
        mutants(code)


@pytest.mark.parametrize(
    "report", ['{"caught": 4}', '{"caught": -1, "missed": 2}', '{"caught": "many", "missed": 2}', "["]
)
def test_a_report_that_cannot_be_read_is_an_error(
    code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: str
) -> None:
    stand_in(tmp_path, monkeypatch, report, 2)
    with pytest.raises(CargoMutantsError, match="cannot be read"):
        mutants(code)


def test_a_run_that_missed_mutants_and_wrote_no_report_is_an_error(
    code: Codebase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", tools(tmp_path / "tools", "cargo", cargo_mutants="exit 2"))
    with pytest.raises(CargoMutantsError, match="cannot be read"):
        mutants(code)
