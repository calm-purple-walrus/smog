"""What a smog script uses of smog-rs, with the adapters smog-rs uses, and the `smog` command with such a script."""

import json
from pathlib import Path

import pytest

import smog_rs
from smog.domain.codebase import Codebase
from smog.infrastructure.cli import main
from smog_rs import BuildSettings, cargo_mutants, rust
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Function
from tests.test_support.workspaces import MANIFEST, content, folder_codebase, package, workspace

BASE = """\
pub fn deep(a: u8) -> u8 {
    if a > 1 {
        if a > 2 {
            return 3;
        }
    }
    a
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore]
    fn runs() {
        assert_eq!(super::deep(0), 0);
    }
}
"""
HEAD = BASE.replace("    a\n}", "    let b = a;\n    b\n}") + "\npub fn added() {}\n"

SCRIPT = """
from smog import Block, Warn, gate, measurement, policy
from smog_rs import BuildSettings, rust


@measurement(always_print=True)
def function_lines(codebase, function):
    return rust(codebase).lines_of(function)


@policy
def functions_nest_shallowly(codebase):
    for function in rust(codebase).functions:
        if function.nesting > 1:
            yield Block(function, f"nested {function.nesting} deep, complexity {function.complexity}")


@policy
def tests_are_not_ignored(codebase):
    for test in rust(codebase, BuildSettings(set_test=True)).tests:
        if test.is_ignored:
            yield Warn(codebase, f"ignored test at {test.place}")


@gate
def functions_do_not_grow(base, head):
    old = {function.path: function for function in rust(base).functions}
    for function in rust(head).functions:
        if function.path not in old:
            yield Warn(function, "new function")
        elif function_lines(head, function) > function_lines(base, old[function.path]):
            yield Block(function, f"{function_lines(base, old[function.path])} -> {function_lines(head, function)} lines")
"""


@pytest.fixture(scope="module")
def folders(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the package `app` twice: as `base`, and as `head`, where a function grew and one was added."""
    folder = tmp_path_factory.mktemp("exports")
    package(folder / "base", {"src/lib.rs": BASE})
    package(folder / "head", {"src/lib.rs": HEAD})
    return folder


@pytest.fixture(scope="module")
def head(folders: Path) -> Codebase:
    return folder_codebase(folders / "head")


@pytest.fixture(scope="module")
def base(folders: Path) -> Codebase:
    return folder_codebase(folders / "base")


def named(codebase: Codebase, name: str) -> Function:
    (found,) = [function for function in rust(codebase).functions if function.name == name]
    return found


def test_smog_rs_exports_everything_a_smog_script_uses_of_it() -> None:
    assert set(smog_rs.__all__) == {"rust", "cargo_mutants", "BuildSettings"}
    assert BuildSettings() == BuildSettings(set_test=False)


def test_rust_reads_the_workspace_without_tests(head: Codebase) -> None:
    read = rust(head)
    assert [crate.name for crate in read.crates] == ["app"]
    assert [function.path for function in read.functions] == ["app::deep", "app::added"]
    deep = named(head, "deep")
    assert (deep.nesting, read.lines_of(deep), deep.complexity) == (2, 7, 3)
    assert read.tests == ()


def test_rust_reads_with_the_build_settings_given(head: Codebase) -> None:
    with_tests = rust(head, BuildSettings(set_test=True))
    assert [function.path for function in with_tests.functions] == ["app::deep", "app::added", "app::tests::runs"]
    (test,) = with_tests.tests
    assert test.is_ignored and not test.should_panic


def test_rust_reads_the_workspace_of_the_manifest_given_with_its_lint_levels(tmp_path: Path) -> None:
    manifest = MANIFEST + '\n[lints.rust]\nunsafe_code = "forbid"\n'
    workspace(tmp_path / "tools", {"Cargo.toml": manifest, "src/lib.rs": "pub fn tool() {}\n"})
    read = rust(folder_codebase(tmp_path), manifest_path="tools/Cargo.toml")
    assert [function.path for function in read.functions] == ["app::tool"]
    assert [(str(level.place), level.lint, level.level.value) for level in read.switches.levels] == [
        ("tools/Cargo.toml:7", "unsafe_code", "forbid")
    ]


def test_a_codebase_is_read_once_for_each_build_settings_and_manifest(head: Codebase, base: Codebase) -> None:
    assert rust(head) is rust(head) is rust(head, BuildSettings(), "Cargo.toml")
    assert rust(head, BuildSettings(set_test=True)) is rust(head, BuildSettings(set_test=True))
    assert rust(head, BuildSettings(set_test=True)) is not rust(head)
    assert rust(base) is not rust(head)


def test_the_smog_command_runs_a_script_that_uses_smog_rs(
    folders: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "smog.py").write_text(SCRIPT)
    before = content(folders)
    status = main(["--full", f"--head={folders / 'head'}", f"--base={folders / 'base'}", str(tmp_path / "smog.py")])
    printed = capsys.readouterr()
    lines = [line for line in printed.out.splitlines() if line and not line.startswith(("┏", "┃", "┡", "│", "└"))]
    assert (status, printed.err) == (1, "")
    footer = lines.pop()
    assert footer.startswith("Full report: ")
    assert "\n\nFull report: " in printed.out
    saved = json.loads(Path(footer.removeprefix("Full report: ")).read_text())
    assert saved["exit_code"] == status
    assert saved["measurements"] and saved["sections"]
    assert lines == [
        "Smog blocked · 2 warnings",
        "❌ Blockers (2)",
        "    policy functions_nest_shallowly",
        "        app::deep: nested 2 deep, complexity 3",
        "    gate functions_do_not_grow",
        "        app::deep: 6 -> 7 lines",
        "⚠️ Warnings (2)",
        "    policy tests_are_not_ignored",
        # The test is placed at its function.
        "        codebase: ignored test at src/lib.rs:15",
        "    gate functions_do_not_grow",
        "        app::added: new function",
    ]
    # Nothing but the build folders is written into a codebase.
    assert content(folders) == before


def test_cargo_mutants_gives_the_mutants_of_a_crate(tmp_path: Path) -> None:
    package(
        tmp_path,
        {"src/lib.rs": "pub fn two() -> u8 {\n    2\n}\n\n#[test]\nfn is_two() {\n    assert_eq!(two(), 2);\n}\n"},
    )
    codebase = folder_codebase(tmp_path)
    found = cargo_mutants(codebase, rust(codebase).crates[0])
    assert isinstance(found, Mutants) and found.tried > 0 and found.caught == found.tried
    assert cargo_mutants(codebase, rust(codebase).crates[0]) is found
