from pathlib import PurePath

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.application.workflows import ReadMutants, ReadRust
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.lints import Level, LintLevel, Switches
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.places import Place
from smog_rs.domain.rust import Crate, Rust
from smog_rs.ports import LintLevels, Mutations, RustCode
from tests.test_support.rust import DEFAULT, WITH_TESTS

MANIFEST = CodebasePath("Cargo.toml")
LEVEL = LintLevel(Place(MANIFEST, 3, 1), "dead_code", Level.ALLOW)
APP = Crate(name="app", folder=CodebasePath("."))
OTHER = Crate(name="other", folder=CodebasePath("other"))


class Tools(RustCode, LintLevels, Mutations):
    """Stands in for every tool, and lists what it was asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[object, ...]] = []

    def code(self, codebase: Codebase, build_settings: BuildSettings, manifest_path: CodebasePath) -> Rust:
        self.asked.append(("code", codebase, build_settings, manifest_path))
        return Rust(crates=(APP,))

    def lint_levels(self, codebase: Codebase, manifest_path: CodebasePath) -> Switches:
        self.asked.append(("lint_levels", codebase, manifest_path))
        return Switches((LEVEL,))

    def mutants(self, codebase: Codebase, crate: Crate, build_settings: BuildSettings) -> Mutants:
        self.asked.append(("mutants", codebase, crate, build_settings))
        return Mutants(10, 7)


def codebase() -> Codebase:
    return Codebase(PurePath("/code"))


def test_the_rust_is_the_code_with_the_lint_levels() -> None:
    tools, head = Tools(), codebase()
    rust = ReadRust(tools, tools)(head, DEFAULT, MANIFEST)
    assert (rust.crates, rust.switches) == ((APP,), Switches((LEVEL,)))
    assert tools.asked == [("code", head, DEFAULT, MANIFEST), ("lint_levels", head, MANIFEST)]


def test_a_codebase_is_read_once_for_each_build_settings_and_manifest_path() -> None:
    tools, head, base = Tools(), codebase(), codebase()
    read = ReadRust(tools, tools)
    first = read(head, DEFAULT, MANIFEST)
    # Another workflow object and equal arguments return what the first call kept.
    other = Tools()
    assert ReadRust(other, other)(head, BuildSettings(), CodebasePath("Cargo.toml")) is first
    assert (len(tools.asked), other.asked) == (2, [])

    with_tests = read(head, WITH_TESTS, MANIFEST)
    other_manifest = read(head, DEFAULT, CodebasePath("tools/Cargo.toml"))
    of_base = read(base, DEFAULT, MANIFEST)
    assert len({id(each) for each in (first, with_tests, other_manifest, of_base)}) == 4
    assert [asked[2:] for asked in tools.asked if asked[0] == "code"] == [
        (DEFAULT, MANIFEST),
        (WITH_TESTS, MANIFEST),
        (DEFAULT, CodebasePath("tools/Cargo.toml")),
        (DEFAULT, MANIFEST),
    ]
    assert [asked[2] for asked in tools.asked if asked[0] == "lint_levels"] == [
        MANIFEST,
        MANIFEST,
        CodebasePath("tools/Cargo.toml"),
        MANIFEST,
    ]
    assert read(head, WITH_TESTS, MANIFEST) is with_tests


def test_the_mutants_of_a_crate_are_read_once_for_each_codebase_crate_and_build_settings() -> None:
    tools, head, base = Tools(), codebase(), codebase()
    read = ReadMutants(tools)
    assert read(head, APP, DEFAULT) == Mutants(10, 7)
    # Another workflow object and equal arguments return what the first call kept.
    other = Tools()
    assert ReadMutants(other)(head, APP, BuildSettings()) == Mutants(10, 7)
    assert read(head, APP, DEFAULT) == Mutants(10, 7)
    assert (tools.asked, other.asked) == ([("mutants", head, APP, DEFAULT)], [])
    read(head, OTHER, DEFAULT)
    read(head, APP, WITH_TESTS)
    read(base, APP, DEFAULT)
    assert tools.asked[1:] == [
        ("mutants", head, OTHER, DEFAULT),
        ("mutants", head, APP, WITH_TESTS),
        ("mutants", base, APP, DEFAULT),
    ]


def test_the_rust_and_the_mutants_of_a_codebase_are_kept_apart() -> None:
    tools, head = Tools(), codebase()
    rust = ReadRust(tools, tools)(head, DEFAULT, MANIFEST)
    assert ReadMutants(tools)(head, rust.crates[0], DEFAULT) == Mutants(10, 7)
    assert ReadRust(tools, tools)(head, DEFAULT, MANIFEST) is rust
