from pathlib import PurePath

import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.lints import Level, LintLevel
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.places import Place, Span
from smog_rs.domain.types import Bound, Kind
from tests.test_support.rust import place


def test_a_place_is_a_line_and_a_column_of_a_file() -> None:
    assert str(Place(CodebasePath("src/a.rs"), 12, 5)) == "src/a.rs:12"
    assert Place(CodebasePath("src/a.rs"), 12).column == 1
    assert Place(CodebasePath("a.rs"), 1, 2) == Place(CodebasePath("a.rs"), 1, 2) != Place(CodebasePath("a.rs"), 1, 3)
    for line, column in ((0, 1), (1, 0)):
        with pytest.raises(DomainError):
            Place(CodebasePath("a.rs"), line, column)


def test_build_settings_default_to_those_of_cargo_build() -> None:
    assert BuildSettings() == BuildSettings(
        set_test=False,
        features=frozenset(),
        no_default_features=False,
        target=None,
        cfg_overrides=frozenset(),
        extra_env={},
        extra_args=(),
        sysroot="discover",
    )


def test_the_default_feature_stays_off_only_with_named_features() -> None:
    assert BuildSettings(features=frozenset({"testing"}), no_default_features=True).no_default_features
    assert BuildSettings(no_default_features=True).features == frozenset()
    with pytest.raises(DomainError, match="only with named features"):
        BuildSettings(features="all", no_default_features=True)


def test_build_settings_are_a_key() -> None:
    environment = {"RUSTFLAGS": "-D warnings", "CARGO_HOME": None}
    settings = BuildSettings(set_test=True, extra_env=environment, sysroot=PurePath("/toolchain"))
    same = BuildSettings(set_test=True, extra_env=dict(reversed(environment.items())), sysroot=PurePath("/toolchain"))
    assert {settings: "kept"}[same] == "kept"
    assert len({settings, BuildSettings(set_test=True), BuildSettings(), BuildSettings(target="wasm32-wasip1")}) == 4
    environment["RUSTFLAGS"] = "changed"
    assert settings.extra_env == {"RUSTFLAGS": "-D warnings", "CARGO_HOME": None}


def test_the_tests_catch_no_more_mutants_than_were_tried() -> None:
    assert (Mutants(tried=10, caught=7).tried, Mutants(tried=10, caught=7).caught) == (10, 7)
    assert Mutants(0, 0) == Mutants(tried=0, caught=0)
    for tried, caught in ((1, 2), (1, -1)):
        with pytest.raises(DomainError):
            Mutants(tried, caught)


def test_a_span_lies_in_one_file_and_does_not_end_before_it_starts() -> None:
    a, b = CodebasePath("src/a.rs"), CodebasePath("src/b.rs")
    made = Span(Place(a, 2, 5), Place(a, 4, 1))
    assert (made.file, str(made), made.from_expansion) == (a, "src/a.rs:2", False)
    assert Span(Place(a, 2, 5), Place(a, 2, 5)).start == Place(a, 2, 5)
    for end in (Place(b, 4), Place(a, 2, 4), Place(a, 1, 9)):
        with pytest.raises(DomainError):
            Span(Place(a, 2, 5), end)


def test_a_lint_level_says_whether_it_allows() -> None:
    assert LintLevel(place(), "clippy::unwrap_used", Level.ALLOW).is_allow
    assert not any(LintLevel(place(), "dead_code", level).is_allow for level in (Level.WARN, Level.DENY, Level.FORBID))


def test_a_bound_is_named_by_the_last_part_of_its_path() -> None:
    assert Bound("core::clone::Clone").name == "Clone"
    assert Bound("Clone").name == "Clone"


def test_a_kind_reads_as_its_keyword() -> None:
    assert f"a {Kind.STRUCT} became a {Kind.ENUM}" == "a struct became a enum"


def test_a_text_where_a_set_is_wanted_is_an_error_and_any_collection_is_taken_as_a_set() -> None:
    with pytest.raises(DomainError, match="cfg_overrides is a set"):
        BuildSettings(cfg_overrides="debug_assertions")  # pyright: ignore[reportArgumentType]
    with pytest.raises(DomainError, match="features is"):
        BuildSettings(features="extra")  # pyright: ignore[reportArgumentType]
    written = BuildSettings(features=["extra"], cfg_overrides={"debug_assertions"})  # pyright: ignore[reportArgumentType]
    assert written == BuildSettings(features=frozenset({"extra"}), cfg_overrides=frozenset({"debug_assertions"}))
    assert hash(written) == hash(
        BuildSettings(features=frozenset({"extra"}), cfg_overrides=frozenset({"debug_assertions"}))
    )
