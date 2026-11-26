"""The `Rust` and what its crates hold."""

from dataclasses import replace
from pathlib import PurePosixPath

import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import File as CodebaseFile
from smog_rs.domain import expressions as expr
from smog_rs.domain import functions
from smog_rs.domain.comments import Comment, CommentKind
from smog_rs.domain.expressions import BlockExpression, ExpressionStatement, PathExpression, ReturnExpression
from smog_rs.domain.lints import Level, LintLevel, Suppression, Switches
from smog_rs.domain.measures import clippy_lines
from smog_rs.domain.places import PathOccurrence, Span, Token, TokenKind
from smog_rs.domain.rust import (
    Crate,
    Dependency,
    DependencyKind,
    File,
    Implementation,
    ItemMacro,
    Module,
    Rust,
    Trait,
    TraitReference,
    Use,
    Variant,
    source_span,
)
from smog_rs.domain.types import Kind, Visibility
from tests.test_support.rust import (
    LIB,
    enum,
    field,
    function,
    implementation,
    library,
    module,
    outside,
    place,
    rust_of,
    span,
    struct,
    trait,
    use,
)


def test_function_queries_include_parameter_patterns_and_nested_body_nodes() -> None:
    typ = outside("Point")
    parameter = expr.StructPattern(span=span(), path="Point", type=typ)
    name = expr.IdentifierPattern(span=span(2), name="value")
    field = expr.FieldExpression(span=span(2), operand=PathExpression(span=span(2), path="point"), field="position")
    index = expr.TupleIndexingExpression(span=span(2), operand=field, index=0)
    binding = expr.LetStatement(span=span(2), pattern=name, initializer=index)
    fn = function(
        parameters=(functions.Parameter(span=span(), type=typ, pattern=parameter),),
        body=BlockExpression(span=span(2), statements=(binding,)),
    )

    assert fn.struct_patterns == (parameter,)
    assert fn.field_accesses == (index, field)
    assert fn.let_statements == (binding,)
    assert binding.binds_a_plain_name
    assert not replace(binding, pattern=replace(name, subpattern=parameter)).binds_a_plain_name
    assert not replace(binding, pattern=parameter).binds_a_plain_name


def test_a_struct_pattern_can_name_every_field_even_with_rest() -> None:
    x = field("x")
    point = struct("Point", "app", x, field("y"))
    shape = enum("Shape", "app", Variant(span=span(), name="Mark", fields=(x,)))
    code = rust_of(library(types=[point, shape]))
    named = expr.StructPatternField(span=span(), name="x", pattern=expr.WildcardPattern(span=span()))
    pattern = expr.StructPattern(span=span(), path="Point", type=use(point), has_rest=True, fields=(named,))

    assert code.names_every_field(pattern) is False
    complete = replace(pattern, fields=(named, replace(named, name="y")))
    assert code.names_every_field(complete) is True
    assert code.names_every_field(replace(complete, has_rest=False)) is True
    variant = replace(pattern, type=use(shape), path="Mark", refers_to="app::Shape::Mark")
    assert code.names_every_field(variant) is True
    assert code.names_every_field(replace(variant, fields=())) is False
    assert code.names_every_field(replace(variant, refers_to=None)) is None
    assert code.names_every_field(replace(pattern, type=outside("External"))) is None
    union = replace(point, kind=Kind.UNION)
    union_code = rust_of(library(types=[union]))
    assert union_code.names_every_field(replace(pattern, has_rest=False)) is False


def test_a_crate_is_matched_by_its_name() -> None:
    crate = Crate(name="app", folder=CodebasePath("code/app"))
    assert (crate.path, crate.name, str(crate.folder)) == ("app", "app", "code/app")
    assert (
        crate
        == Crate(name="app", folder=CodebasePath("elsewhere"))
        != Crate(name="other", folder=CodebasePath("code/app"))
    )


def test_a_crate_holds_what_is_in_its_folder_and_in_no_crate_inside_it() -> None:
    outer = Crate(name="outer", folder=CodebasePath("code"), crates_inside=(CodebasePath("code/inner"),))
    inner = Crate(name="inner", folder=CodebasePath("code/inner"))
    held = {
        path: (outer.holds(PurePosixPath(path)), inner.holds(PurePosixPath(path)))
        for path in ("code/src/lib.rs", "code/inner/src/lib.rs", "code/inner", "code/innermost/a.rs", "other/a.rs")
    }
    assert held == {
        "code/src/lib.rs": (True, False),
        "code/inner/src/lib.rs": (False, True),
        "code/inner": (False, True),
        "code/innermost/a.rs": (True, False),
        "other/a.rs": (False, False),
    }


def test_a_rust_names_the_crate_of_the_workspace_that_a_dependency_is_on() -> None:
    on_domain = Dependency(name="domain", is_a_crate_of_the_workspace=True)
    on_serde = Dependency(name="serde", kinds=frozenset({DependencyKind.DEV}))
    from_a_registry = Dependency(name="domain")
    app = library("app", "app", dependencies=(on_domain, on_serde, from_a_registry))
    domain = library("domain", "domain")
    rust = rust_of(app, domain)
    assert [rust.crate_named_by(d) for d in app.dependencies] == [domain, None, None]
    assert rust.crate_named_by(on_domain) is domain
    with pytest.raises(DomainError):
        rust_of(app).crate_named_by(on_domain)


def test_a_module_is_matched_by_its_path_from_the_root_module() -> None:
    player = module("player", "app::domain", "src/domain/player.rs")
    app = library("app", ".", module("domain"), player)
    assert (app.modules[0].path, player.path, player.name) == ("app", "app::domain::player", "player")
    assert player.file_paths == (CodebasePath("src/domain/player.rs"),)
    assert [held.path for held in app.modules] == ["app", "app::domain", "app::domain::player"]
    assert rust_of(app).crate_of(player) is app


def test_a_root_module_that_is_no_library_says_what_cargo_builds_from_it() -> None:
    binary = Module(name="app", built_as="binary of game-host")
    assert (binary.path, binary.name) == ("app (binary of game-host)", "app")
    assert module("run", binary.path).path == "app (binary of game-host)::run"
    with pytest.raises(DomainError):
        Module(name="inner", within="app", built_as="binary of game-host")


def test_a_type_definition_holds_its_fields_or_its_variants() -> None:
    name, positional, to = field("name"), field("0"), field("to")
    moving = Variant(span=span(2), name="Moving", fields=(to,))
    player, state = struct("Player", "app", name, positional), enum("State", "app", moving)
    assert (player.path, player.is_struct, state.is_struct) == ("app::Player", True, False)
    assert not replace(player, kind=Kind.UNION).is_struct
    assert (player.fields, player.variants) == ((name, positional), ())
    assert (state.fields, state.variants, moving.fields) == ((), (moving,), (to,))
    assert (name.is_positional, positional.is_positional) == (False, True)
    assert player == struct("Player", "app", line=9) != struct("Player", "app::inner")
    with pytest.raises(DomainError):
        replace(player, kind=Kind.ENUM)
    with pytest.raises(DomainError):
        replace(player, variants=(moving,))


def test_a_module_declares_only_what_lies_at_its_path() -> None:
    with pytest.raises(DomainError):
        module("inner", functions=[function("run", "other")])
    with pytest.raises(DomainError):
        module("inner", types=[struct("Player", "other")])
    with pytest.raises(DomainError):
        module("inner", traits=[trait("Named", "other")])
    with pytest.raises(DomainError):
        Trait(span=span(), path="app::Named", items=(function("name", "app"),))
    with pytest.raises(DomainError):
        Implementation(span=span(), type=outside("u8"), items=(function("name", "app"),))


def test_a_rust_names_the_implementations_and_the_methods_of_a_type_definition() -> None:
    player, other = struct("Player"), struct("Other")
    name, fmt, free = function("name"), function("fmt"), function("free")
    inherent = implementation(player, functions=[name])
    display = implementation(player, "core::fmt::Display", functions=[fmt])
    for_u8 = Implementation(span=span(), type=outside("u8"))
    app = library(types=[player, other], implementations=[inherent, display, for_u8], functions=[free])
    rust = rust_of(app)
    assert rust.implementations_of(player) == (inherent, display)
    assert rust.methods_of(player) == inherent.functions
    assert (rust.implementations_of(other), rust.methods_of(other)) == ((), ())
    assert [rust.implementation_of(found) for found in (*inherent.functions, *display.functions, free)] == [
        inherent,
        display,
        None,
    ]
    with pytest.raises(DomainError):
        Implementation(span=span(), type=use(player), trait_arguments=(outside("u8"),))


def test_a_rust_names_the_trait_of_an_implementation() -> None:
    player = struct("Player")
    named = trait("Named")
    inherent, of_named, of_display = (
        implementation(player),
        implementation(player, named),
        implementation(player, "core::fmt::Display"),
    )
    rust = rust_of(library(types=[player], traits=[named], implementations=[inherent, of_named, of_display]))
    assert rust.trait_of(inherent) is None
    assert rust.trait_of(of_named) is named
    display = rust.trait_of(of_display)
    assert display is not None and (display.path, display.name) == (
        "core::fmt::Display",
        "Display",
    )


def test_a_function_is_matched_by_the_path_of_what_declares_it_and_its_name() -> None:
    player, attrs = struct("Player"), struct("PlayerAttrs")
    from_ = "core::convert::From"
    named = trait("Named", "app", function("name"))
    paths = [
        function("run").path,
        implementation(player, functions=[function("to_attrs")]).functions[0].path,
        implementation(player, from_, use(attrs), functions=[function("from")]).functions[0].path,
        implementation(player, from_, outside("Vec", outside("u8")), functions=[function("from")]).functions[0].path,
        named.functions[0].path,
    ]
    assert paths == [
        "app::run",
        "<app::Player>::to_attrs",
        "<app::Player as core::convert::From<app::PlayerAttrs>>::from",
        "<app::Player as core::convert::From<Vec<u8>>>::from",
        "app::Named::name",
    ]
    assert (named.path, named.name) == ("app::Named", "Named")
    assert library(traits=[named]).traits == (named,)
    assert function("run") == function("run", line=9) != function("other")


def test_a_function_that_returns_a_result_has_the_error_it_returns() -> None:
    problem = outside("Problem")
    returning = [outside("core::result::Result", outside("u8"), problem), outside("u8"), None]
    assert [function("run", returns=returns).error for returns in returning] == [problem, None, None]
    assert function("run", returns=outside("core::result::Result", outside("u8"))).error is None


def test_a_module_declares_its_items_in_the_order_written() -> None:
    imported = Use(span=span(1), text="crate::domain::Player")
    player, run = struct("Player", line=2), function("run", line=3)
    methods = implementation(player, functions=[function("name")])
    named = trait("Named", "app", function("name"), function("id"))
    declared = module("app", None, items=[imported, player, run, methods, named])
    assert declared.items == (imported, player, run, methods, named)
    assert (declared.types, declared.functions) == ((player,), (run,))
    assert (declared.implementations, declared.traits) == ((methods,), (named,))
    assert [function.path for function in named.functions] == ["app::Named::name", "app::Named::id"]


def test_a_rust_names_the_crate_that_holds_a_target() -> None:
    player = struct("Player", "app::inner")
    method, named_name, run, go = function("name"), function("name"), function("run"), function("go", "other")
    methods = implementation(player, functions=[method])
    named = trait("Named", "app::inner", named_name)
    inner = module("inner", types=[player], implementations=[methods], traits=[named])
    app, other = library("app", ".", inner, functions=[run]), library("other", "other", functions=[go])
    rust = rust_of(app, other)
    held = (inner, player, *methods.functions, *named.functions, run)
    assert [rust.crate_of(target) for target in held] == [app] * 5
    assert rust.crate_of(go) is other
    with pytest.raises(DomainError):
        rust.crate_of(function("unknown"))


def test_a_type_is_made_of_types() -> None:
    player, attrs = struct("Player"), struct("PlayerAttrs")
    made = outside("HashMap", use(player), outside("Vec", use(attrs)))
    assert (str(made), made.path) == (
        "HashMap<Player, Vec<PlayerAttrs>>",
        "HashMap<app::Player, Vec<app::PlayerAttrs>>",
    )
    rust = rust_of(library(types=[player, attrs]))
    assert rust.definitions_of(made) == {player, attrs}
    assert (rust.definition_of(made), rust.definition_of(use(player))) == (None, player)
    assert rust_of(library(types=[player])).definitions_of(made) == {player}


def test_a_type_can_contain_a_mutable_reference() -> None:
    value = outside("u8")
    mutable = outside("&mut", value)
    assert mutable.contains_mutable_reference
    assert outside("Result", value, outside("Option", mutable)).contains_mutable_reference
    assert not outside("Option", outside("&", value)).contains_mutable_reference
    assert not outside("*mut", value).contains_mutable_reference


def test_types_match_if_a_definition_stands_in_for_its_partner() -> None:
    player, attrs, other = struct("Player"), struct("PlayerAttrs"), struct("Other")
    pairs = {(player, attrs)}
    assert use(player).matches(use(attrs), pairs) and use(attrs).matches(use(player), pairs)
    assert use(player).matches(use(player), ()) and not use(player).matches(use(attrs), ())
    assert outside("Vec", use(player)).matches(outside("Vec", use(attrs)), pairs)
    assert not outside("Vec", use(player)).matches(outside("Vec", use(other)), pairs)
    assert not outside("Vec", use(player)).matches(outside("Option", use(attrs)), pairs)
    assert not outside("Vec", use(player)).matches(outside("Vec"), pairs)
    assert outside("u8").matches(outside("u8"), ()) and not outside("u8").matches(outside("u16"), ())


def test_module_scopes_preserve_declaration_owners_and_source_order() -> None:
    player = struct("Player")
    methods = implementation(player, functions=[function("first"), function("second")])
    named = trait("Named", "app", function("name"))
    app = module("app", None, items=[methods, player, named])

    assert app.scopes == (app, methods, named)
    assert methods.items == methods.functions and [f.name for f in methods.functions] == ["first", "second"]
    assert named.items == named.functions and [f.name for f in named.functions] == ["name"]
    empty = module("empty")
    assert empty.scopes == (empty,)


def test_a_rust_lists_what_its_crates_hold() -> None:
    player = struct("Player", "app::inner")
    methods = implementation(player, functions=[function("name")])
    named = trait("Named", "other", function("name"))
    run, go = function("run"), function("go", "other")
    inner = module("inner", types=[player], implementations=[methods])
    app = library("app", ".", inner, functions=[run])
    other = library("other", "other", traits=[named], functions=[go])
    rust = rust_of(app, other)
    assert rust.crates == (app, other)
    assert rust.modules == (app.modules[0], inner, other.modules[0])
    assert (rust.types, rust.implementations) == ((player,), (methods,))
    assert list(rust.functions) == [run, *methods.functions, go, *named.functions]


def test_a_rust_finds_what_is_written_in_a_file() -> None:
    a, b = "src/a.rs", "src/b.rs"
    in_a, in_b = function("in_a", "app", 3, a), function("in_b", "app", 3, b)
    test = functions.Test(place(5, a), is_ignored=True)
    tested = function("tested", "app", 5, a, tests=(test,))
    player = struct("Player", line=9, file=a)
    comment = Comment(span=span(1, a), text="// a", kind=CommentKind.LINE)
    suppression = Suppression(span=span(2, a), path="allow", input="(dead_code)", lints=("dead_code",))
    level = LintLevel(place(4, "Cargo.toml"), "dead_code", Level.ALLOW)
    files = [
        File(path=CodebasePath(a), text="", tokens=(), paths=(), comments=(comment,), suppressions=(suppression,)),
        File(path=CodebasePath(b), text="", tokens=(), paths=()),
    ]
    app = library(types=[player], functions=[in_a, in_b, tested])
    rust = rust_of(app, files=files).with_switches(Switches((level,)))
    file_a, file_b, manifest = CodebaseFile(a, ""), CodebaseFile(b, ""), CodebaseFile("Cargo.toml", "")
    assert (rust.functions_in(file_a), rust.functions_in(file_b)) == ((in_a, tested), (in_b,))
    assert (rust.types_in(file_a), rust.types_in(file_b)) == ((player,), ())
    assert (rust.tests, rust.tests_in(file_a), rust.tests_in(file_b)) == ((test,), (test,), ())
    assert (rust.comments_in(file_a), rust.comments_in(files[1])) == ((comment,), ())
    assert rust.file(CodebasePath(a)) is files[0]
    with pytest.raises(DomainError):
        rust.file(CodebasePath("src/c.rs"))
    assert (rust.suppressions_in(file_a), rust.suppressions_in(file_b)) == ((suppression,), ())
    assert (rust.lint_levels_in(manifest), rust.lint_levels_in(file_a)) == ((level,), ())
    assert rust_of(app, files=files).switches == Switches()


def test_a_rust_says_whether_it_has_a_target() -> None:
    kept = module("kept", types=[struct("Player", "app::kept")])
    manager, go = struct("Manager", "app::added"), function("go", "app::added")
    added = module("added", types=[manager], functions=[go])
    old = library("app", ".", kept, functions=[function("run")])
    new = library("app", ".", kept, added, functions=[function("run")])
    base, head = rust_of(old), rust_of(new)
    in_head = (new, new.modules[0], added, manager, go, kept.types[0])
    assert [target in head for target in in_head] == [True] * 6
    assert [target in base for target in in_head] == [True, True, False, False, False, True]
    assert CodebaseFile("src/lib.rs", "") not in head


_WRITTEN = """fn run() {
    // a comment

    let a = 1; /* x */
    /* a
       block */
    let s = "

";
}
"""


def _at(line: int, column: int, last_line: int, end: int) -> Span:
    return Span(place(line, LIB, column), place(last_line, LIB, end))


def _written(*comments: Comment) -> Rust:
    tokens = (
        Token(TokenKind.KEYWORD, _at(1, 1, 1, 3)),
        Token(TokenKind.IDENTIFIER, _at(1, 4, 1, 7)),
        *(Token(TokenKind.PUNCTUATION, _at(1, col, 1, col + 1)) for col in (7, 8, 10)),
        Token(TokenKind.KEYWORD, _at(4, 5, 4, 8)),
        Token(TokenKind.IDENTIFIER, _at(4, 9, 4, 10)),
        Token(TokenKind.PUNCTUATION, _at(4, 11, 4, 12)),
        Token(TokenKind.LITERAL, _at(4, 13, 4, 14)),
        Token(TokenKind.PUNCTUATION, _at(4, 14, 4, 15)),
        Token(TokenKind.KEYWORD, _at(7, 5, 7, 8)),
        Token(TokenKind.IDENTIFIER, _at(7, 9, 7, 10)),
        Token(TokenKind.PUNCTUATION, _at(7, 11, 7, 12)),
        Token(TokenKind.LITERAL, _at(7, 13, 9, 2)),
        Token(TokenKind.PUNCTUATION, _at(9, 2, 9, 3)),
        Token(TokenKind.PUNCTUATION, _at(10, 1, 10, 2)),
    )
    return rust_of(
        library(), files=[File(path=CodebasePath(LIB), text=_WRITTEN, tokens=tokens, paths=(), comments=comments)]
    )


def test_a_rust_counts_the_lines_of_a_span_that_hold_code() -> None:
    rust = _written(
        Comment(span=_at(2, 5, 2, 17), text="// a comment", kind=CommentKind.LINE),
        Comment(span=_at(4, 16, 4, 23), text="/* x */", kind=CommentKind.BLOCK),
        Comment(span=_at(5, 5, 6, 16), text="/* a\n       block */", kind=CommentKind.BLOCK),
    )
    assert rust.lines_of_code(_at(1, 1, 10, 2)) == 6
    assert rust.lines_of_code(_at(4, 1, 6, 16)) == 1
    assert rust.lines_of_code(_at(4, 16, 4, 23)) == 0
    assert rust.lines_of_code(_at(1, 1, 11, 1)) == 6  # right after the final newline
    with pytest.raises(DomainError):
        rust.lines_of_code(_at(4, 1, 12, 1))
    with pytest.raises(DomainError):
        rust.lines_of_code(span(1, "src/other.rs"))


def test_blank_lines_and_code_lines_retain_literal_and_comment_boundaries() -> None:
    first = Comment(span=_at(2, 5, 2, 17), text="// a comment", kind=CommentKind.LINE)
    trailing = Comment(span=_at(4, 16, 4, 23), text="/* x */", kind=CommentKind.BLOCK)
    leading = Comment(span=_at(5, 5, 6, 16), text="/* a\n       block */", kind=CommentKind.BLOCK)
    file = _written(first, trailing, leading).files[0]
    assert file.blank_lines == {3}
    assert file.code_lines(excluding=(_at(4, 1, 6, 16),)) == {1, 7, 8, 9, 10}


def test_nested_block_entries_keep_returns_and_tail_expressions_distinct() -> None:
    tail = PathExpression(span=span(3), path="value")
    inner = BlockExpression(span=span(2, last_line=4), final_expression=tail)
    returned = ExpressionStatement(span=span(5), expression=ReturnExpression(span=span(5)))
    statement = ExpressionStatement(span=inner.span, expression=inner)
    body = BlockExpression(span=span(1, last_line=6), statements=(statement, returned))
    assert function(body=body).blocks == (body, inner)
    assert body.entries == (statement, returned)
    assert body.final_expression is None
    assert expr.is_return_statement(returned)
    assert inner.entries == (tail,)
    assert expr.expression_of(statement) is inner
    assert source_span(statement).spans_several_lines


def test_a_rust_counts_the_lines_of_a_function_as_clippy_does() -> None:
    rust, body = _written(), BlockExpression(span=_at(1, 10, 10, 2))
    # Lines 4, 7 and 9; the empty line in the text and the comments are no code, and neither are the braces.
    assert rust.lines_of(function("run", body=body)) == 3
    assert rust.lines_of(function("run", body=body, is_async=True)) == 5
    assert rust.lines_of(function("run")) is None


def test_clippy_takes_what_follows_two_slashes_for_a_comment_also_in_a_text() -> None:
    assert clippy_lines('let a = "\n// in a text\n";') == 2
    # clippy does not nest block comments: `c */` is code to it.
    assert clippy_lines("/* a /* b */ c */\n1") == 2


def test_a_function_that_returns_a_result_takes_off_every_way_out_of_its_complexity() -> None:
    returning = BlockExpression(
        span=span(),
        statements=(
            ExpressionStatement(
                span=span(), expression=ReturnExpression(span=span(), value=PathExpression(span=span(), path="x"))
            ),
        )
        * 2,
    )
    result = outside("core::result::Result", outside("u8"), outside("Problem"))
    assert function("run", body=returning, returns=result).complexity == 1
    assert function("run", body=returning).complexity == 0
    assert function("run").complexity is None


def test_a_field_says_who_can_name_it() -> None:
    private, in_the_crate = field("a"), field("b", visibility=Visibility.IN_THE_CRATE)
    public = field("c", visibility=Visibility.PUBLIC)
    assert [each.is_public for each in (private, in_the_crate, public)] == [False, False, True]
    assert [each.is_visible_outside_its_module for each in (private, in_the_crate, public)] == [False, True, True]


def test_derived_impls_are_visible_to_type_policies_and_absent_from_written_items() -> None:
    player = struct("Player")
    derived = implementation(player, "core::ops::Deref")
    invoked = ItemMacro(span=span(), path="declare")
    root = Module(name="app", items=(player, invoked), derived_implementations=(derived,))
    rust = rust_of(Crate(name="app", folder=CodebasePath("."), modules=(root,)))
    assert root.items == (player, invoked)
    assert rust.implementations_of(player) == (derived,)
    assert rust.trait_of(derived) == TraitReference(path="core::ops::Deref")
    assert rust.functions == ()
    with pytest.raises(DomainError):
        replace(root, derived_implementations=(implementation(player, "Debug", functions=[function("fmt")]),))


def test_source_tokens_retain_literal_boundaries_and_ignore_comments() -> None:
    rust = _written()
    source = rust.file(CodebasePath(LIB))
    tokens = [(t.kind, source.text_of(t.span)) for t in source.tokens_in(_at(7, 13, 9, 3))]
    assert tokens == [(TokenKind.LITERAL, '"\n\n"'), (TokenKind.PUNCTUATION, ";")]
    assert source.code_lines(_at(4, 15, 6, 16)) == set()
    assert rust.lines_of_code(source) == 6
    empty = File(path=CodebasePath("empty.rs"), text="", tokens=(), paths=())
    assert rust_of(library(), files=[empty]).lines_of_code(empty) == 0


def test_type_paths_keep_the_rust_form_of_compound_types() -> None:
    player = use(struct("Player"))
    for form, expected in (
        ("&mut", "&mut app::Player"),
        ("&", "&app::Player"),
        ("*const", "*const app::Player"),
        ("[_; 4]", "[app::Player; 4]"),
        ("[_]", "[app::Player]"),
        ("()", "(app::Player,)"),
    ):
        ty = outside(form, player)
        assert ty.path == expected


def test_a_file_preserves_carriage_returns_in_source_ranges() -> None:
    source = File(path=CodebasePath(LIB), text="a\r\nb\r", tokens=(), paths=())
    assert source.line_texts == ("a", "b\r")
    assert source.text_of(_at(1, 1, 2, 3)) == "a\r\nb\r"


def test_layers_can_select_normal_dependencies_and_each_leaf_of_an_import() -> None:
    deps = [
        Dependency(name="app", kinds=frozenset({DependencyKind.BUILD})),
        Dependency(name="ports", kinds=frozenset({DependencyKind.NORMAL, DependencyKind.DEV})),
    ]
    assert [d.name for d in deps if DependencyKind.NORMAL in d.kinds] == ["ports"]
    source = File(
        path=CodebasePath(LIB),
        text="use crate::{a, b};",
        tokens=(),
        paths=(
            PathOccurrence(span=_at(1, 13, 1, 14), segments=("crate", "a"), declaration=place(1, "src/a.rs")),
            PathOccurrence(span=_at(1, 16, 1, 17), segments=("crate", "b"), declaration=place(1, "src/b.rs")),
        ),
    )
    assert [(source.text_of(p.span), str(p.declaration.file)) for p in source.paths if p.declaration] == [
        ("a", "src/a.rs"),
        ("b", "src/b.rs"),
    ]
