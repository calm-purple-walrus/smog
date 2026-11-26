"""What `RustAnalyzer` reads of code that macros write and are given, and its lines of production code."""

from pathlib import Path

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.rust import Rust
from tests.test_support.reads import function_at, type_at
from tests.test_support.rust import DEFAULT, LIB
from tests.test_support.workspaces import at, package

MACROS = "crates/geometry/src/macros.rs"
MODULE = "geometry::macros"


def test_what_a_macro_call_or_a_derive_writes_has_no_place_and_is_left_out(read: Rust) -> None:
    [module] = [module for module in read.modules if module.path == MODULE]
    written = [function.name for function in read.functions if function.path.startswith((MODULE, f"<{MODULE}"))]
    # Neither `named_at_the_call` and `named_by_the_macro`, which `macro_rules` macros write, nor `name`, which a
    # derive writes.
    assert sorted(written) == ["method", "renamed", "under_an_attribute_macro", "uses_the_derive"]
    assert sorted(definition.name for definition in module.types) == [
        "UnderAnAttributeMacro",
        "WithDerives",
    ]


def test_an_item_under_an_attribute_macro_is_read_where_it_is_written(read: Rust, workshop: Codebase) -> None:
    function = function_at(read, f"{MODULE}::under_an_attribute_macro")
    assert function.place == at(workshop, MACROS, "under_an_attribute_macro")
    assert function.body is not None
    before, after = function.body.entries
    assert after.span.start.line == before.span.end.line + 2
    assert before.span.end.line + 1 in read.file(function.place.file).blank_lines
    assert [each.path for each in function.attributes] == ["macros::kept"]
    definition = type_at(read, f"{MODULE}::UnderAnAttributeMacro")
    assert definition.place == at(workshop, MACROS, "UnderAnAttributeMacro", "pub struct UnderAnAttributeMacro {")
    assert [(field.name, field.documentation) for field in definition.fields] == [("field", "Kept.")]
    assert [method.place for method in read.methods_of(definition)] == [
        at(workshop, MACROS, "method", "pub fn method(&self)")
    ]


def test_a_function_is_named_as_its_attribute_macro_gives_it_back(read: Rust, workshop: Codebase) -> None:
    assert function_at(read, f"{MODULE}::renamed").place == at(workshop, MACROS, "given_another_name")


def test_a_derive_gives_a_type_its_implementations(read: Rust) -> None:
    derived = type_at(read, f"{MODULE}::WithDerives")
    assert sorted(each.trait_path for each in read.implementations_of(derived) if each.trait_path is not None) == [
        "core::clone::Clone",
        "core::cmp::PartialEq",
        "core::fmt::Debug",
        "geometry::Named",
    ]
    assert [field.name for field in derived.fields] == ["value"]


def test_cfg_ranges_follow_the_selected_build(read: Rust, tested: Rust) -> None:
    path = CodebasePath("crates/geometry/src/conditions.rs")
    for rust, excluded, included in [
        (read, "only_in_tests", "never_in_tests"),
        (tested, "never_in_tests", "only_in_tests"),
    ]:
        file = rust.file(path)
        inactive = [file.text_of(span) for span in file.inactive_code]
        assert any(f"fn {excluded}(" in text for text in inactive)
        assert all(f"fn {included}(" not in text for text in inactive)


def test_a_statement_disabled_by_cfg_has_a_source_range(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    source = "pub fn f() {\n    #[cfg(test)]\n    g();\n}\n\nfn g() {}\n"
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    file = rust.file(CodebasePath(LIB))
    assert any("g()" in file.text_of(span) and span.end.line == 3 for span in file.inactive_code)
