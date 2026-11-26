"""How `RustAnalyzer` reads what is written around the code: blank lines, documentation, comments, attributes,
suppressions and tests."""

from pathlib import Path

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.places import Place
from smog_rs.domain.rust import (
    Constant,
    File,
    Function,
    Implementation,
    ModuleDeclaration,
    Rust,
    Trait,
    TypeAlias,
    Use,
    source_span,
)
from tests.test_support.reads import function_at, module_at, type_at
from tests.test_support.rust import DEFAULT, LIB, WITH_TESTS
from tests.test_support.workspaces import at, package

SPACING, SWITCHES = "crates/geometry/src/spacing.rs", "crates/geometry/src/switches.rs"


def file_at(rust: Rust, path: str) -> File:
    [found] = [file for file in rust.files if file.path == CodebasePath(path)]
    return found


def test_a_module_has_a_scope_for_itself_and_for_each_implementation_and_trait(read: Rust, workshop: Codebase) -> None:
    own, documented, spaced, display = module_at(read, "geometry::spacing").scopes
    assert [type(item) for item in own.items[:6]] == [
        Use,
        Use,
        ModuleDeclaration,
        ModuleDeclaration,
        Function,
        Function,
    ]
    assert source_span(own.items[0]).start == at(workshop, SPACING, "use std::fmt;")
    assert isinstance(documented, Implementation) and isinstance(spaced, Trait)
    one, two, three = documented.items
    required, provided, associated = spaced.items
    assert isinstance(one, Function) and isinstance(two, Function) and isinstance(three, Constant)
    assert isinstance(required, Function) and isinstance(provided, Function) and isinstance(associated, TypeAlias)
    assert (one.name, two.name, three.name) == ("one", "two", "THREE")
    assert (required.name, provided.name, associated.name) == ("required", "provided", "Associated")
    assert source_span(documented.items[2]).start == at(workshop, SPACING, "pub const THREE: u8 = 3;")
    assert [source_span(item).start for item in display.items] == [at(workshop, SPACING, "fn fmt(&self")]
    # A module written inside another has its own scope, in that module.
    assert [len(scope.items) for scope in module_at(read, "geometry::util").scopes] == [2]


def test_blank_lines_and_standalone_and_trailing_comments_keep_their_positions(read: Rust, workshop: Codebase) -> None:
    file = file_at(read, SPACING)
    standalone = at(workshop, SPACING, "// A comment above.")
    trailing = at(workshop, SPACING, "// A comment at the end of a line.")
    positions = {comment.span.start for comment in file.comments}
    assert {standalone, trailing} <= positions
    assert standalone.line - 1 in file.blank_lines
    assert trailing.line not in file.blank_lines


def test_members_keep_their_documentation_and_source_positions(read: Rust, workshop: Codebase) -> None:
    documented = type_at(read, "geometry::spacing::Documented")
    assert [(field.name, field.documentation) for field in documented.fields] == [
        ("first", "The first."),
        ("second", ""),
        ("third", "The third."),
        ("fourth", ""),
        ("fifth", "The fifth."),  # #[doc = "The fifth."], below a comment after a blank line
    ]
    places = [source_span(field).start for field in documented.fields]
    # A member begins with its documentation and its attributes, below the comments above it.
    assert places[0] == at(workshop, SPACING, "/// The first.", "pub struct Documented {\n    /// The first.")
    assert places[3] == at(workshop, SPACING, "pub fourth: u8,")
    assert places[4] == at(workshop, SPACING, '#[doc = "The fifth."]')
    choice = type_at(read, "geometry::spacing::Choice")
    assert [(each.name, each.documentation) for each in choice.variants] == [
        ("First", "The first."),
        ("Second", ""),
        ("Third", ""),
    ]
    [positional] = type_at(read, "geometry::spacing::Positional").fields
    assert (positional.documentation, positional.is_positional) == ("The only one.", True)


def test_the_comments_of_a_file_are_its_line_block_and_documentation_comments(tested: Rust, workshop: Codebase) -> None:
    comments = file_at(tested, SWITCHES).comments
    assert [comment.text for comment in comments] == [
        "//! Checks that are switched off.",
        "// ast-grep-ignore: no-unwrap",
        "/* A block comment. */",
        "// A comment that a macro call is given.",
    ]
    assert comments[1].span.start == at(workshop, SWITCHES, "// ast-grep-ignore: no-unwrap")
    assert comments[2].span.start == at(workshop, SWITCHES, "/* A block comment. */")
    trailing = [each for each in file_at(tested, SPACING).comments if each.text == "// A comment at the end of a line."]
    assert [each.span.start for each in trailing] == [at(workshop, SPACING, "// A comment at the end of a line.")]


def test_the_suppressions_of_a_file_are_its_allow_and_expect_attributes(read: Rust, workshop: Codebase) -> None:
    found = [(each.place, each.lints) for each in file_at(read, SWITCHES).suppressions]
    assert found == [
        (at(workshop, SWITCHES, "#![allow(clippy::needless_return)]"), ("clippy::needless_return",)),
        (at(workshop, SWITCHES, "#[allow(dead_code)]\nfn allowed() {}"), ("dead_code",)),
        (at(workshop, SWITCHES, "#[expect("), ("unused_variables", "clippy::let_and_return")),
        # `built` is set by the build script, so its `cfg_attr` holds and that of `not(built)` does not.
        (at(workshop, SWITCHES, "#[cfg_attr(built, allow(dead_code))]"), ("dead_code",)),
        (at(workshop, SWITCHES, "#[allow(dead_code)]\n    field: u8"), ("dead_code",)),
        (at(workshop, SWITCHES, "#[allow(unused_variables)]"), ("unused_variables",)),
        # One that a macro call is given. What the macro `quiet` adds itself is written in no place of a call.
        (at(workshop, SWITCHES, "#[allow(unused)]"), ("unused",)),
    ]
    assert read.suppressions_in(file_at(read, SWITCHES)) == file_at(read, SWITCHES).suppressions


def test_a_function_has_its_attributes(read: Rust, tested: Rust) -> None:
    marked = function_at(read, "geometry::switches::marked")
    assert [each.path for each in marked.attributes] == ["inline", "must_use"]
    skipped = function_at(read, "geometry::switches::skipped")
    assert [each.path for each in skipped.attributes] == ["mutants::skip"]
    # An attribute under `cfg_attr` is one where the condition holds.
    assert function_at(read, "geometry::switches::skipped_for_tests").attributes == ()
    assert [each.path for each in function_at(tested, "geometry::switches::skipped_for_tests").attributes] == [
        "mutants::skip"
    ]


def test_a_test_is_a_function_with_the_test_attribute_and_says_whether_it_is_ignored_or_should_panic(
    read: Rust, tested: Rust, workshop: Codebase
) -> None:
    assert read.tests == ()
    module = "geometry::switches::tests"
    tests = {name: function_at(tested, f"{module}::{name}").tests[0] for name in ("ignored", "panics", "plain")}
    ignored, panics, plain = tests["ignored"], tests["panics"], tests["plain"]
    assert ignored.place == function_at(tested, f"{module}::ignored").place
    assert (ignored.is_ignored, ignored.should_panic) == (True, False)
    assert (panics.is_ignored, panics.should_panic) == (False, True)
    assert (plain.is_ignored, plain.should_panic) == (False, False)
    # `#[cfg_attr(built, ignore = "built")]`, with the `cfg` that the build script sets.
    [by_the_build_script] = function_at(tested, f"{module}::ignored_by_the_build_script").tests
    assert by_the_build_script.is_ignored


def test_the_tests_are_those_of_every_target_and_a_function_beside_them_is_none(tested: Rust) -> None:
    names = {str(function.path) for function in tested.functions if function.tests}
    # One test for each function, and one more for the second case of `with_cases`.
    assert len(tested.tests) == len(names) + 1
    assert names >= {
        "geometry::tests::helper_gives_one",
        "geometry::tests::slow",
        "geometry::conditions::a_test_outside_a_test_module",
        "journey (test of geometry-cli)::runs",
    }
    assert function_at(tested, "geometry::tests::support").tests == ()
    assert function_at(tested, "journey (test of geometry-cli)::helper").tests == ()


ON_THEIR_OWN_LINES = """#[test]
#[ignore]
fn runs() {}

#[test]
#[should_panic]
fn panics() {
    panic!()
}

#[mutants::skip]
#[allow(dead_code)]
fn skipped() {}
"""


def test_a_test_is_placed_at_its_function_and_a_suppression_at_its_attribute(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    code = package(tmp_path, {LIB: ON_THEIR_OWN_LINES, "tests/journey.rs": ON_THEIR_OWN_LINES})
    rust = rust_analyzer.code(code, WITH_TESTS, CodebasePath("Cargo.toml"))
    for module, file in (("app", LIB), ("journey (test of app)", "tests/journey.rs")):
        runs, panics = function_at(rust, f"{module}::runs"), function_at(rust, f"{module}::panics")
        skipped = function_at(rust, f"{module}::skipped")
        [ignored], [expected_to_panic] = runs.tests, panics.tests
        assert (runs.place.line, ignored.place.line) == (3, 3)
        assert (ignored.is_ignored, ignored.should_panic) == (True, False)
        assert (expected_to_panic.is_ignored, expected_to_panic.should_panic) == (False, True)
        assert (panics.place.line, expected_to_panic.place.line) == (7, 7)
        assert [each.path for each in skipped.attributes] == ["mutants::skip", "allow"]
        assert skipped.place.line == 13
        assert [(each.place, each.lints) for each in file_at(rust, file).suppressions] == [
            (Place(CodebasePath(file), 12, 1), ("dead_code",))
        ]


def test_a_file_that_begins_with_a_byte_order_mark_is_read_with_the_columns_of_the_compiler(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    marked = "\ufeffpub fn one() -> u32 { 1 }\n\n// A comment.\npub fn two() -> u32 {\n    2\n}\n"
    below_a_comment = "\ufeff// Only a comment stands on the first line.\npub fn three() {}\n"
    code = package(
        tmp_path, {LIB: "mod marked;\nmod below;\n", "src/marked.rs": marked, "src/below.rs": below_a_comment}
    )
    rust = rust_analyzer.code(code, DEFAULT, CodebasePath("Cargo.toml"))
    file = CodebasePath("src/marked.rs")
    # The mark is no character of the first line: `one` begins at the eighth.
    assert function_at(rust, "app::marked::one").place == Place(file, 1, 8)
    assert function_at(rust, "app::marked::two").place == Place(file, 4, 8)
    assert [(each.span.start, each.text) for each in file_at(rust, "src/marked.rs").comments] == [
        (Place(file, 3, 1), "// A comment.")
    ]
    assert len(file_at(rust, "src/marked.rs").code_lines()) == 4
    # The mark is no code either.
    assert len(file_at(rust, "src/below.rs").code_lines()) == 1
    [comment] = file_at(rust, "src/below.rs").comments
    assert comment.span.start == Place(CodebasePath("src/below.rs"), 1, 1)


IN_A_VARIANT = """pub enum Event {
    Moved {
        /// Where it started.
        from: u8,
        to: u8,

        speed: u8,
    },
    Pair(u8, u8),
}
"""


def test_variant_fields_keep_their_documentation_and_source_positions(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    rust = rust_analyzer.code(package(tmp_path, {LIB: IN_A_VARIANT}), DEFAULT, CodebasePath("Cargo.toml"))
    moved, pair = type_at(rust, "app::Event").variants
    assert [(each.name, source_span(each).start.line, each.documentation) for each in moved.fields] == [
        ("from", 3, "Where it started."),
        ("to", 5, ""),
        ("speed", 7, ""),
    ]
    assert [each.is_positional for each in pair.fields] == [True, True]


def test_function_references_use_the_path_of_the_resolved_cargo_target(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    from smog_rs.domain.expressions import PathExpression

    code = package(
        tmp_path,
        {
            LIB: "pub fn code() -> u8 { 1 }\n",
            "src/main.rs": "fn code() -> u8 { 2 }\nfn main() { let _ = (code(), app::code()); }\n",
        },
    )
    read = rust_analyzer.code(code, DEFAULT, CodebasePath("Cargo.toml"))
    main = function_at(read, "app (binary of app)::main")
    assert main.body is not None
    assert [path.refers_to for path in main.body.descendants() if isinstance(path, PathExpression)] == [
        function_at(read, "app (binary of app)::code").path,
        function_at(read, "app::code").path,
    ]


def test_documentation_and_visibility_follow_the_active_declaration(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    from smog_rs.domain.types import Visibility

    source = """mod scope {
    #![cfg_attr(all(), doc = r#"inner text"#)]
    #[doc = r#"quoted text"#]
    pub(in crate::scope) struct D {
        #[doc = r#"quoted text"#]
        pub(in crate::scope) field: u8,
    }
    #[cfg_attr(all(), doc = "enabled")]
    #[cfg_attr(any(), doc = "disabled")]
    pub(in crate::scope) fn f() {}
    #[cfg_attr(all(), doc = r#"import docs"#)]
    pub(in crate::scope) use self::D as Other;
}
"""
    read = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    module = module_at(read, "app::scope")
    assert module.documentation == "inner text"
    [definition] = module.types
    [field] = definition.fields
    [function] = module.functions
    [use] = [item for item in module.items if isinstance(item, Use)]
    assert definition.documentation == field.documentation == "quoted text"
    assert function.documentation == "enabled"
    assert use.documentation == "import docs"
    assert definition.visibility is field.visibility is function.visibility is use.visibility is Visibility.PRIVATE


def test_suppressions_only_come_from_active_syntax(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    source = """#[cfg(any())]
#[allow(unused_mut)]
fn disabled() {
    #[allow(unused_variables)]
    let unused = 1;
}

#[cfg_attr(all(), allow(dead_code))]
fn enabled() {}
"""
    read = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    assert [attr.lints for attr in read.files[0].suppressions] == [("dead_code",)]
