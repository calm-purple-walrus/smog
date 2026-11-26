"""The bodies that `RustAnalyzer` reads: statements, nesting, paragraphs, struct patterns, field accesses and
`let` statements."""

from pathlib import Path

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.expressions import (
    ArithmeticOrLogicalExpression,
    BlockExpression,
    FieldExpression,
    FormatArgumentsExpression,
    IfExpression,
    LiteralExpression,
    MacroExpression,
    MacroInvocation,
    Node,
    StructExpression,
    StructPattern,
    is_return_statement,
)
from smog_rs.domain.rust import Function, Rust
from tests.test_support.reads import function_at, type_at
from tests.test_support.rust import DEFAULT, LIB
from tests.test_support.workspaces import at, package

BODIES = "crates/geometry/src/bodies.rs"
MODULE = "geometry::bodies"
TO_ATTRS = "<geometry::bodies::Model>::to_attrs"


def written(block: BlockExpression, first: int) -> list[tuple[int, int]]:
    return [(entry.span.start.line - first, entry.span.end.line - entry.span.start.line + 1) for entry in block.entries]


def test_a_body_has_its_statements_and_the_value_it_ends_with(read: Rust, workshop: Codebase) -> None:
    statements = function_at(read, f"{MODULE}::statements")
    first = at(workshop, BODIES, "let first = input + 1;")
    assert statements.body is not None
    assert statements.body.statements[0].span.start == first
    assert written(statements.body, first.line) == [
        (0, 1),  # let first = input + 1;
        (1, 2),  # let second = first, over two lines
        (3, 3),  # if second > 3 { return 4; }
        (6, 1),  # let third = second;
        (8, 1),  # let fourth = third; below a comment
        (10, 3),  # for, after a blank line
        (13, 4),  # (match ... ); in parentheses
        (17, 3),  # loop
        (20, 1),  # while false {}
        (21, 1),  # fallible(1).ok();
        (22, 1),  # fn declared() {}
        (23, 1),  # declared();
        (24, 4),  # a block
        (28, 1),  # if fourth > 5 { 6 } else { 7 }
    ]
    assert statements.body.final_expression is not None
    assert statements.body.final_expression is statements.body.entries[-1]


def test_a_body_that_ends_with_a_statement_has_no_final_value(read: Rust) -> None:
    ends = function_at(read, f"{MODULE}::ends_with_a_statement")
    assert ends.body is not None
    assert len(ends.body.statements) == 1 and ends.body.final_expression is None
    nothing = function_at(read, "geometry::functions::nothing")
    assert nothing.body is not None and nothing.body.statements == ()


def test_a_function_has_every_block_inside_its_body_but_not_those_of_what_it_declares(
    read: Rust, workshop: Codebase
) -> None:
    statements = function_at(read, f"{MODULE}::statements")
    first = at(workshop, BODIES, "let first = input + 1;").line
    assert [written(block, first) for block in statements.blocks[1:]] == [
        [(4, 1)],  # return 4;
        [(11, 1)],  # drop(step);
        [(18, 1)],  # break;
        [],  # while false {}
        [(25, 1), (26, 1)],  # the block
        [(28, 1)],  # { 6 }
        [(28, 1)],  # { 7 }
    ]
    assert [block.final_expression is not None for block in statements.blocks[1:]][-3:] == [False, True, True]
    assert statements.blocks[0] is statements.body
    # The body of `deep`, which `flat` declares, is no block of `flat`.
    assert function_at(read, f"{MODULE}::flat").blocks[1:] == ()


def test_nesting_counts_the_blocks_and_the_arms_of_a_match_around_the_deepest_code(read: Rust) -> None:
    nesting = {
        name: function_at(read, f"{MODULE}::{name}").nesting for name in ("one_line", "statements", "nests", "flat")
    }
    # `nests`: if, match, arm, closure, if. What `flat` declares does not nest `flat`.
    assert nesting == {"one_line": 0, "statements": 1, "nests": 5, "flat": 0}


def test_blank_lines_inside_a_string_are_part_of_the_literal(read: Rust) -> None:
    function = function_at(read, f"{MODULE}::paragraphs")
    file = read.file(function.place.file)
    assert function.body is not None
    start, end = function.body.span.start.line, function.body.span.end.line
    assert sorted(line - start for line in file.blank_lines if start <= line <= end) == [2, 7, 8]


def pattern_fields(function: Function) -> list[tuple[int, str, list[str], bool]]:
    found: list[tuple[int, str, list[str], bool]] = []
    for pattern in function.struct_patterns:
        assert pattern.type is not None
        found.append(
            (pattern.span.start.line, pattern.type.path, [field.name for field in pattern.fields], pattern.has_rest)
        )
    return found


def test_a_struct_pattern_has_its_type_named_fields_and_rest(read: Rust, workshop: Codebase) -> None:
    function = function_at(read, f"{MODULE}::patterns")
    attrs, shape = "geometry::bodies::Attrs", "geometry::types::Shape"
    first = at(workshop, BODIES, "let Attrs { name, size } = attrs;")
    assert function.struct_patterns[0].span.start == at(workshop, BODIES, "Attrs { name, size } = attrs;")
    assert [(line - first.line, ty, fields, rest) for line, ty, fields, rest in pattern_fields(function)] == [
        (0, attrs, ["name", "size"], False),
        (2, attrs, ["name"], True),
        (4, attrs, ["name", "size"], True),  # The rest pattern is written even when all fields are named.
        (5, shape, ["width"], True),
    ]
    for index, path in ((0, attrs), (3, shape)):
        ty = function.struct_patterns[index].type
        assert ty is not None and read.definition_of(ty) is type_at(read, path)
    assert pattern_fields(function_at(read, "<geometry::bodies::Attrs>::taken_apart"))[0][1:] == (attrs, ["name"], True)
    # The syntax generated by matches! lives on the invocation, outside the written patterns.
    assert function.body is not None
    pending = list(function.body.children)
    expanded_patterns: list[StructPattern] = []
    while pending:
        node = pending.pop()
        if isinstance(node, StructPattern) and node.span.from_expansion:
            expanded_patterns.append(node)
        pending.extend(node.expansion or () if isinstance(node, MacroExpression) else node.children)
    assert any(
        pattern.span.start.line == first.line + 8 and [f.name for f in pattern.fields] == ["size"]
        for pattern in expanded_patterns
    )


def test_a_field_access_has_its_span_and_the_type_that_declares_the_field(read: Rust, workshop: Codebase) -> None:
    function = function_at(read, f"{MODULE}::calls")
    first = at(workshop, BODIES, "let kept = model.to_attrs();").line
    attrs = "geometry::bodies::Attrs"
    accesses = function.field_accesses
    assert [(a.span.start.line - first, a.declared_by and a.declared_by.path) for a in accesses] == [
        (2, attrs),  # model.to_attrs().name
        (3, attrs),  # &model.to_attrs().size
    ]
    assert accesses[0].span.start == at(workshop, BODIES, "model.to_attrs().name", "let read = model.to_attrs().name;")
    assert accesses[0].declared_by is not None and read.definition_of(accesses[0].declared_by) is type_at(read, attrs)
    assert function.body is not None
    assert any(
        isinstance(n, MacroExpression) and n.path == "println" and n.span.start.line == first + 17
        for n in function.body.descendants()
    )


def test_a_struct_pattern_in_the_parameters_of_a_function_is_read_like_one_in_its_body(
    read: Rust, workshop: Codebase
) -> None:
    function = function_at(read, f"{MODULE}::in_the_parameters")
    attrs = "geometry::bodies::Attrs"
    assert [(p.span.start, p.type and p.type.path, p.has_rest) for p in function.struct_patterns] == [
        (at(workshop, BODIES, "Attrs { name, .. }: Attrs"), attrs, True),
        (at(workshop, BODIES, "Attrs { name: other, size: _ }"), attrs, False),
    ]
    ty = function.struct_patterns[0].type
    assert ty is not None and read.definition_of(ty) is type_at(read, attrs)


def test_a_body_that_nests_deeper_than_python_calls_itself_is_read(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    terms = 1500
    source = f"pub fn deep() -> u64 {{\n    {' + '.join(['1'] * terms)}\n}}\n\npub fn flat() -> u64 {{\n    1\n}}\n"
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    deep = function_at(rust, "app::deep")
    assert (deep.nesting, deep.complexity, rust.lines_of(deep)) == (0, 1, 1)
    assert deep.body is not None and len(deep.body.entries) == 1


def test_a_comment_above_an_item_in_a_body_is_no_line_of_the_statement(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    source = (
        "pub fn imports(a: u8) -> u8 {\n"
        "    // Why this import is here.\n"
        "    use std::convert::identity;\n"
        "    identity(a)\n"
        "}\n"
    )
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    imports = function_at(rust, "app::imports")
    assert imports.body is not None
    assert written(imports.body, 1) == [(2, 1), (3, 1)]


LETS = """pub struct Attrs {
    pub name: u8,
    pub size: u8,
}

pub fn make() -> Attrs {
    Attrs { name: 1, size: 2 }
}

pub fn lets() -> u8 {
    let attrs = make();
    let Attrs { name, size } = make();
    let (first, second) = (name, size);
    let whole @ Attrs { .. } = make();
    let closure = |given: Attrs| {
        let inner = given;
        inner.name
    };
    first + second + attrs.name + whole.size + closure(make())
}
"""


def test_a_body_has_its_let_statements(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    rust = rust_analyzer.code(package(tmp_path, {LIB: LETS}), DEFAULT, CodebasePath("Cargo.toml"))
    read = function_at(rust, "app::lets").let_statements
    assert [
        (each.span.start.line, each.pattern.type and each.pattern.type.path, each.binds_a_plain_name) for each in read
    ] == [
        (11, "app::Attrs", True),
        (12, "app::Attrs", False),
        (13, "(u8, u8)", False),
        # A name beside a pattern takes the value apart too.
        (14, "app::Attrs", False),
        (15, "impl Fn(Attrs) -> u8", True),
        (16, "app::Attrs", True),
    ]
    assert function_at(rust, "app::make").let_statements == ()


RETURNS = """pub fn early(flag: bool) -> u8 {
    if flag {
        return 1;
    }
    let value = 2;
    return value;
}

pub fn value() -> u8 {
    let value = 2;
    value
}
"""


def test_a_statement_says_whether_it_is_a_return(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    rust = rust_analyzer.code(package(tmp_path, {LIB: RETURNS}), DEFAULT, CodebasePath("Cargo.toml"))
    early, value = function_at(rust, "app::early"), function_at(rust, "app::value")
    assert early.body is not None and value.body is not None
    assert [(each.span.start.line, is_return_statement(each)) for each in early.body.statements] == [
        (2, False),
        (5, False),
        (6, True),
    ]
    assert early.body.final_expression is None
    assert [is_return_statement(each) for each in early.blocks[1].entries] == [True]
    assert [is_return_statement(each) for each in value.body.entries] == [False, False]


def test_format_arguments_preserve_the_template_and_explicit_operands(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    source = """
pub fn formatted(flag: bool, captured: u8) -> String {
    format!("{} {captured} {named}", if flag { 1 } else { 2 }, named = captured + 1)
}
pub fn logged(flag: bool) { eprintln!("{}", if flag { 1 } else { 0 }); }
pub fn captured(value: i32) { let _ = format_args!("{value}"); }
"""
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))

    def arguments_of(name: str) -> FormatArgumentsExpression:
        function = function_at(rust, f"app::{name}")
        assert function.body is not None
        pending: list[Node] = [function.body]
        while pending:
            node = pending.pop()
            if isinstance(node, FormatArgumentsExpression):
                return node
            pending.extend(node.expansion or () if isinstance(node, MacroInvocation) else node.children)
        raise AssertionError(f"{name} has no formatted arguments")

    formatted = arguments_of("formatted")
    assert isinstance(formatted.template, LiteralExpression)
    assert formatted.template.text == '"{} {captured} {named}"'
    assert [name for name, _ in formatted.arguments] == [None, "named"]
    first, second = (value for _, value in formatted.arguments)
    assert isinstance(first, IfExpression) and isinstance(second, ArithmeticOrLogicalExpression)
    assert formatted.children == (formatted.template, first, second)
    assert function_at(rust, "app::formatted").complexity == 2
    captured = arguments_of("captured")
    assert isinstance(captured.template, LiteralExpression) and captured.template.text == '"{value}"'
    assert captured.arguments == ()
    assert isinstance(arguments_of("logged").arguments[0][1], IfExpression)
    assert function_at(rust, "app::logged").complexity == 2


def test_incomplete_macro_operands_leave_the_expansion_unavailable(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    source = """
macro_rules! index { () => { a[] } }
macro_rules! group { () => { (#[cfg(any())] 4) } }
pub fn example() { let a = [4]; let _ = index!(); let _ = group!(); }
"""
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    function = function_at(rust, "app::example")
    assert function.body is not None
    assert [(n.path, n.expansion) for n in function.body.descendants() if isinstance(n, MacroExpression)] == [
        ("index", None),
        ("group", None),
    ]
    assert function.complexity is None


def test_raw_record_field_names_match_the_declaration(tmp_path: Path, rust_analyzer: RustAnalyzer) -> None:
    source = """
pub struct Record { pub r#type: bool }
pub fn read(value: Record) -> bool {
    let Record { r#type } = value;
    let rebuilt = Record { r#type };
    rebuilt.r#type
}
"""
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    function = function_at(rust, "app::read")
    field = type_at(rust, "app::Record").fields[0].name
    assert field == "type"
    assert function.struct_patterns[0].fields[0].name == field
    assert function.body is not None
    [constructed] = [node for node in function.body.descendants() if isinstance(node, StructExpression)]
    assert constructed.fields[0].name == field
    assert isinstance(function.body.final_expression, FieldExpression)
    assert function.body.final_expression.field == field
