"""Where `RustAnalyzer` lets cargo build: in folders of the workspace that are kept between runs."""

import subprocess
from pathlib import Path

import pytest

from smog.domain.codebase import Codebase, Revision
from smog.domain.paths import CodebasePath
from smog.infrastructure.data import files
from smog_rs.adapters.cargo_command import workspace
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.adapters.rust_analyzer.loading import BuildFolders
from tests.test_support.rust import DEFAULT, LIB, WITH_TESTS
from tests.test_support.workspaces import content, folder_codebase, package

MANIFEST = CodebasePath("Cargo.toml")
BY_BUILD_SCRIPT = "#[cfg(one)]\npub fn one() {}\n#[cfg(two)]\npub fn two() {}\n"


def says(option: str) -> dict[str, str]:
    """A package whose build script sets the configuration option, and that has a function under it."""
    script = (
        "fn main() {\n"
        '    println!("cargo::rustc-check-cfg=cfg(one, two)");\n'
        f'    println!("cargo::rustc-cfg={option}");\n'
        "}\n"
    )
    return {LIB: BY_BUILD_SCRIPT, "build.rs": script}


def revision(repository: Path, folder: Path, option: str) -> Codebase:
    """A revision of the repository whose build script sets the option, exported to `folder`."""
    package(folder, says(option))
    return folder_codebase(repository).at(Revision("main"), folder)


def names(adapter: RustAnalyzer, codebase: Codebase) -> set[str]:
    return {function.name for function in adapter.code(codebase, DEFAULT, MANIFEST).functions}


def built(build_folder: Path) -> dict[Path, int]:
    """When each build script in the build folder was last built."""
    return {file: file.stat().st_mtime_ns for file in build_folder.rglob("build_script_build") if file.is_file()}


def test_a_folder_builds_in_its_workspace_and_a_second_run_builds_nothing_again(tmp_path: Path) -> None:
    code = package(tmp_path, says("one"))
    before = content(tmp_path)
    assert names(RustAnalyzer(), code) == {"main", "one"}
    build_folder = tmp_path / "target/smog-rs/folder"
    first = built(build_folder)
    assert first
    # Another run of Smog: a new adapter. Other build settings build in the same folder.
    assert names(RustAnalyzer(), code) == {"main", "one"}
    assert RustAnalyzer().code(code, WITH_TESTS, MANIFEST).functions
    assert built(build_folder) == first
    assert content(tmp_path) == before
    # cargo is told the build folder, and leaves nothing beside it.
    assert [each.name for each in (tmp_path / "target").iterdir()] == ["smog-rs"]
    assert {each.name for each in (tmp_path / "target/smog-rs").iterdir()} == {".gitignore", "folder"}


def test_a_changed_file_is_built_again_in_the_kept_folder(tmp_path: Path) -> None:
    code = package(tmp_path, says("one"))
    assert names(RustAnalyzer(), code) == {"main", "one"}
    (tmp_path / "build.rs").write_text(says("two")["build.rs"])
    assert names(RustAnalyzer(), code) == {"main", "two"}


@pytest.mark.parametrize("first", ["folder", "revision"])
def test_a_folder_and_a_revision_of_one_repository_never_build_in_one_folder(tmp_path: Path, first: str) -> None:
    codebases = {
        "folder": package(tmp_path / "repository", says("one")),
        "revision": revision(tmp_path / "repository", tmp_path / "exported", "two"),
    }
    adapter = RustAnalyzer()
    order = (first, *(each for each in codebases if each != first))
    read = {name: names(adapter, codebases[name]) for name in order}
    assert read == {"folder": {"main", "one"}, "revision": {"main", "two"}}
    # Both build in the repository, and nothing is written where the revision was exported to.
    kept = tmp_path / "repository/target/smog-rs"
    assert {each.name for each in kept.iterdir()} == {".gitignore", "folder", "revision-1"}
    assert built(kept / "folder") and built(kept / "revision-1")
    assert not (tmp_path / "exported/target").exists()


@pytest.mark.parametrize("order", [("one", "two"), ("two", "one")])
def test_two_revisions_of_one_run_each_build_in_a_folder_of_their_own(tmp_path: Path, order: tuple[str, str]) -> None:
    package(tmp_path / "repository", says("one"))
    revisions = {option: revision(tmp_path / "repository", tmp_path / option, option) for option in ("one", "two")}
    adapter = RustAnalyzer()
    read = {option: names(adapter, revisions[option]) for option in order}
    assert read == {"one": {"main", "one"}, "two": {"main", "two"}}
    kept = tmp_path / "repository/target/smog-rs"
    assert built(kept / "revision-1") and built(kept / "revision-2")
    assert not (kept / "folder").exists()


def test_a_revision_keeps_its_folder_for_the_whole_run(tmp_path: Path) -> None:
    package(tmp_path / "repository", says("one"))
    base = revision(tmp_path / "repository", tmp_path / "base", "one")
    head = revision(tmp_path / "repository", tmp_path / "head", "two")
    kept = tmp_path / "repository/target/smog-rs"
    folders = BuildFolders()
    assert folders.of(base, workspace(base, MANIFEST)) == kept / "revision-1"
    assert folders.of(head, workspace(head, MANIFEST)) == kept / "revision-2"
    assert folders.of(base, workspace(base, MANIFEST)) == kept / "revision-1"
    assert (kept / ".gitignore").read_text() == "*\n"


def test_the_files_of_a_codebase_do_not_hold_what_cargo_built(tmp_path: Path) -> None:
    """In a repository of git, also one that does not ignore `target`."""
    code = package(tmp_path, says("one"))
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    listed = {str(file.path) for file in files(code)}
    assert listed == {"Cargo.toml", "Cargo.lock", LIB, "build.rs"}
    assert names(RustAnalyzer(), code) == {"main", "one"}
    assert built(tmp_path / "target/smog-rs/folder")
    assert {str(file.path) for file in files(folder_codebase(tmp_path))} == listed
    shown = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "target" not in shown.stdout
