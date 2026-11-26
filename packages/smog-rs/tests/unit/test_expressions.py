"""Statements, expressions and patterns, and the complexity counted from them."""

from smog_rs.domain.expressions import (
    ArrayExpression,
    AssignmentExpression,
    AwaitExpression,
    BlockExpression,
    BlockModifier,
    ClosureExpression,
    CompoundAssignmentExpression,
    EmptyStatement,
    ErrorPropagationExpression,
    Expression,
    ExpressionStatement,
    IdentifierPattern,
    IfExpression,
    ItemKind,
    ItemStatement,
    IteratorLoopExpression,
    LetStatement,
    MacroExpression,
    MacroPattern,
    MatchArm,
    MatchExpression,
    PathExpression,
    PredicateLoopExpression,
    ReturnExpression,
    Statement,
    StructPattern,
    StructPatternField,
    WildcardPattern,
)
from smog_rs.domain.measures import cognitive_complexity
from tests.test_support.rust import function, span

AT = span()


def _path(name: str) -> PathExpression:
    return PathExpression(span=AT, path=name)


def _block(*statements: Statement, modifier: BlockModifier | None = None) -> BlockExpression:
    return BlockExpression(span=AT, statements=statements, modifier=modifier)


def _statement(expression: Expression) -> ExpressionStatement:
    return ExpressionStatement(span=AT, expression=expression)


def test_a_node_lists_what_is_written_in_it_in_the_order_written() -> None:
    condition, then, otherwise = _path("ready"), _block(), _block()
    branch = IfExpression(span=AT, condition=condition, consequence=then, alternative=otherwise)
    pattern, value = IdentifierPattern(span=AT, name="x"), _path("y")
    bound = LetStatement(span=AT, pattern=pattern, initializer=value)
    body = BlockExpression(span=AT, statements=(bound,), final_expression=branch)
    assert branch.children == (condition, then, otherwise)
    assert body.children == (bound, branch)
    assert list(body.descendants()) == [bound, pattern, value, branch, condition, then, otherwise]


def test_what_a_macro_expands_to_is_not_written_in_it() -> None:
    expanded = _path("x")
    invoked = MacroExpression(span=AT, path="vec", expansion=(expanded,))
    assert (invoked.children, invoked.expansion) == ((), (expanded,))
    assert list(_block(_statement(invoked)).descendants()) == [_statement(invoked), invoked]


def test_function_nesting_counts_written_blocks_and_match_arm_lists() -> None:
    assert function("run").nesting is None
    assert function("run", body=_block()).nesting == 0
    scrutinized = _block(_statement(_block()))
    match = MatchExpression(span=AT, scrutinee=scrutinized)
    assert function("run", body=_block(_statement(match))).nesting == 2
    arm = MatchArm(span=AT, pattern=WildcardPattern(span=AT), expression=_block(_statement(_block())))
    match = MatchExpression(span=AT, scrutinee=_path("x"), arms=(arm,))
    assert function("run", body=_block(_statement(match))).nesting == 3


def test_the_complexity_of_a_body_is_counted_as_clippy_counts_it() -> None:
    tried = ErrorPropagationExpression(span=AT, operand=_path("x"))
    branch = IfExpression(span=AT, condition=_path("a"), consequence=_block(_statement(tried)))
    arms = (
        MatchArm(span=AT, pattern=WildcardPattern(span=AT), expression=_path("one")),
        MatchArm(span=AT, pattern=WildcardPattern(span=AT), guard=_path("g"), expression=_path("two")),
    )
    matched = MatchExpression(span=AT, scrutinee=_path("v"), arms=arms)
    looped = PredicateLoopExpression(span=AT, condition=_path("w"), body=_block())
    expanded = MacroExpression(span=AT, path="m", expansion=(looped,))
    in_a_closure = ClosureExpression(span=AT, body=IfExpression(span=AT, condition=_path("z"), consequence=_block()))
    in_async = _block(
        _statement(IfExpression(span=AT, condition=_path("z"), consequence=_block())), modifier=BlockModifier.ASYNC
    )
    item = ItemStatement(span=AT, kind=ItemKind.USE)
    body = _block(*map(_statement, (branch, matched, expanded, in_a_closure, in_async)), item)
    # 1, the `if`, the `?`, the `match` with two arms, the guard, and the `while` the macro expands to.
    assert cognitive_complexity(body, returns_a_result=False) == 6
    assert cognitive_complexity(body, returns_a_result=True) == 5
    # A `return` right after a `return` without a value is no way out of its own.
    returning = _block(*(_statement(ReturnExpression(span=AT)) for _ in range(3)))
    assert cognitive_complexity(returning, returns_a_result=False) == 1
    assert cognitive_complexity(returning, returns_a_result=True) == 0


def test_a_return_after_a_while_loop_is_a_way_out_of_its_own() -> None:
    looped = PredicateLoopExpression(span=AT, condition=_path("w"), body=_block(_statement(ReturnExpression(span=AT))))
    after = _block(_statement(looped), _statement(ReturnExpression(span=AT)))
    # 1 and the `while`; both `return`s are ways out, and one, half of them, is taken off.
    assert cognitive_complexity(after, returns_a_result=False) == 1


def test_a_return_after_a_closure_is_a_way_out_of_its_own() -> None:
    closure = ClosureExpression(span=AT, body=_path("x"))
    after = _block(*map(_statement, (ReturnExpression(span=AT), closure, ReturnExpression(span=AT))))
    # Both `return`s are ways out: clippy visits the closure between them. One, half of them, is taken off.
    assert cognitive_complexity(after, returns_a_result=False) == 0


def test_loops_awaits_and_a_match_of_one_arm_count_as_clippy_counts_them() -> None:
    each = IteratorLoopExpression(span=AT, pattern=WildcardPattern(span=AT), iterator=_path("xs"), body=_block())
    awaited = AwaitExpression(span=AT, operand=_path("f"))
    one_arm = MatchExpression(
        span=AT,
        scrutinee=_path("v"),
        arms=(MatchArm(span=AT, pattern=WildcardPattern(span=AT), expression=_path("a")),),
    )
    assert cognitive_complexity(_block(*map(_statement, (each, awaited, one_arm))), returns_a_result=False) == 3


def test_a_const_block_and_the_length_of_an_array_are_bodies_of_their_own() -> None:
    branch = IfExpression(span=AT, condition=_path("z"), consequence=_block())
    constant = BlockExpression(span=AT, final_expression=branch, modifier=BlockModifier.CONST)
    repeated = ArrayExpression(span=AT, elements=(_path("x"),), length=branch)
    assert cognitive_complexity(_block(_statement(constant), _statement(repeated)), returns_a_result=False) == 1


def test_written_patterns_distinguish_rest_wildcards_and_bindings() -> None:
    bound = IdentifierPattern(span=AT, name="id")
    field = StructPatternField(span=AT, name="id", pattern=bound)

    def pattern(field: StructPatternField, rest: bool) -> StructPattern:
        return StructPattern(span=AT, path="RowAttrs", fields=(field,), has_rest=rest)

    ignored = StructPatternField(span=AT, name="id", pattern=WildcardPattern(span=AT))
    # The same definition has one field in all cases. The product can reject either spelling independently.
    for item, expected in (
        (pattern(field, False), (False, False)),
        (pattern(field, True), (True, False)),
        (pattern(ignored, False), (False, True)),
    ):
        assert (item.has_rest, any(isinstance(f.pattern, WildcardPattern) for f in item.fields)) == expected


def test_local_declarations_and_macro_expansions_have_distinct_traversal_boundaries() -> None:
    item = ItemStatement(span=AT, kind=ItemKind.FUNCTION)
    expanded = ReturnExpression(span=AT)
    call = MacroExpression(span=AT, path="early", expansion=(expanded,))
    body = _block(item, _statement(call))
    assert tuple(body.descendants()) == (item, _statement(call), call)
    assert call.expansion == (expanded,)
    assert not isinstance(MacroPattern(span=AT, path="pat"), Expression)


def test_complexity_visits_an_assignment_value_before_its_destination() -> None:
    value = IfExpression(
        span=AT,
        condition=_path("flag"),
        consequence=BlockExpression(span=AT, final_expression=_path("one")),
        alternative=BlockExpression(span=AT, final_expression=ReturnExpression(span=AT)),
    )
    for assigned in (
        AssignmentExpression(span=AT, left=_path("x"), right=value),
        CompoundAssignmentExpression(span=AT, operator="+=", left=_path("x"), right=value),
    ):
        body = _block(_statement(assigned), _statement(ReturnExpression(span=AT)))
        assert cognitive_complexity(body, returns_a_result=False) == 1


def test_only_counted_unavailable_expansions_make_complexity_unknown() -> None:
    unknown = MacroExpression(span=AT, path="choose")
    assert cognitive_complexity(_block(_statement(unknown)), returns_a_result=False) is None
    empty = MacroExpression(span=AT, path="choose", expansion=())
    assert cognitive_complexity(_block(_statement(empty)), returns_a_result=False) == 1
    closure = ClosureExpression(span=AT, body=unknown)
    assert cognitive_complexity(_block(_statement(closure)), returns_a_result=False) == 1


def test_block_keeps_the_semicolon_and_the_local_binding_named_by_a_path() -> None:
    use = PathExpression(span=span(5), path="x", refers_to=span(2).start)
    empty = EmptyStatement(span=span(4))
    block = _block(empty, _statement(use))
    assert tuple(block.descendants()) == (empty, _statement(use), use)
    assert use.refers_to == span(2).start
