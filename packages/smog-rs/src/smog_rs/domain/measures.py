from smog_rs.domain.expressions import (
    ArrayExpression,
    AssignmentExpression,
    AwaitExpression,
    BlockExpression,
    BlockModifier,
    ClosureExpression,
    CompoundAssignmentExpression,
    ErrorPropagationExpression,
    Expression,
    GroupedExpression,
    IfExpression,
    ItemStatement,
    IteratorLoopExpression,
    MacroInvocation,
    MatchExpression,
    Node,
    PredicateLoopExpression,
    ReturnExpression,
)


def cognitive_complexity(body: BlockExpression, returns_a_result: bool) -> int | None:
    """The complexity of a body by the rule of clippy's lint `cognitive_complexity`, which counts on the body as
    the compiler lowers it. It starts at 1. Each `if`, `while`, `for`, `?` and `.await` adds 1, and so does a
    `match` with more than one arm and each guard of an arm. A macro invocation counts as the code it expands to.
    A closure, an `async` block, a `const` block, the length of an array `[value; length]` and an item are bodies
    of their own and count nothing. Then the ways out are taken off again: every `?`, and every `return` that does
    not come right after a `return` without a value; all of them for a function that returns a `Result`, and half
    of them, rounded down, for any other function; but nothing if that is more than what was counted.
    None if a counted macro has no available expansion."""
    complexity, ways_out = 1, 0
    previous: Expression | None = None
    pending: list[Node | None] = [body]
    while pending:
        node = pending.pop()
        if node is None:
            # The compiler ends the body of a `while` with a `break`, which comes before what follows the loop.
            previous = None
            continue
        if _is_a_body_of_its_own(node):
            # clippy visits a closure, an `async` block or a `const` block, but not what it holds.
            previous = node if isinstance(node, Expression) else previous
            continue
        complexity += _branches(node)
        if isinstance(node, ErrorPropagationExpression) or (
            isinstance(node, ReturnExpression) and not isinstance(previous, ReturnExpression)
        ):
            ways_out += 1
        if isinstance(node, Expression) and not isinstance(node, MacroInvocation | GroupedExpression):
            previous = node
        inside = list(node.children)
        if isinstance(node, ArrayExpression) and node.length is not None:
            inside = list(node.elements)
        if isinstance(node, AssignmentExpression | CompoundAssignmentExpression):
            # The HIR visitor visits the value before the destination for both forms of assignment.
            inside = [node.right, node.left]
        if isinstance(node, MacroInvocation):
            if node.expansion is None:
                return None
            inside = list(node.expansion)
        if isinstance(node, PredicateLoopExpression | AwaitExpression):
            pending.append(None)
        pending.extend(reversed(inside))
    taken_off = ways_out if returns_a_result else ways_out // 2
    return complexity - taken_off if complexity >= taken_off else complexity


def _is_a_body_of_its_own(node: Node) -> bool:
    return isinstance(node, ItemStatement | ClosureExpression) or (
        isinstance(node, BlockExpression) and node.modifier in (BlockModifier.ASYNC, BlockModifier.CONST)
    )


def _branches(node: Node) -> int:
    """What the node itself adds to the complexity of a body."""
    if isinstance(
        node,
        IfExpression | PredicateLoopExpression | IteratorLoopExpression | ErrorPropagationExpression | AwaitExpression,
    ):
        return 1
    if not isinstance(node, MatchExpression):
        return 0
    return (1 if len(node.arms) > 1 else 0) + sum(1 for arm in node.arms if arm.guard is not None)


def clippy_lines(text: str) -> int:
    """How many lines of `text` hold code, by the procedure of clippy's lint `too_many_lines`: on each line, text
    before `//` or `/*` is code, a `/*` opens a comment that ends at the next `*/`, and nothing else counts as a
    comment."""
    count, in_comment = 0, False
    for written in split_lines(text):
        line, has_code = written, False
        while line := line.lstrip():
            if in_comment:
                end = line.find("*/")
                if end < 0:
                    break
                line, in_comment = line[end + 2 :], False
                continue
            block, single = _index_or_length(line, "/*"), _index_or_length(line, "//")
            has_code |= block > 0 and single > 0
            if block < single:
                line, in_comment = line[block + 2 :], True
                continue
            break
        count += has_code
    return count


def split_lines(text: str) -> tuple[str, ...]:
    """The lines of `text` as Rust splits them: at each line feed, without a carriage return before it, and
    without an empty line after a last line feed."""
    *complete, last = text.split("\n")
    lines = [line.removesuffix("\r") for line in complete]
    if last:
        lines.append(last)
    return tuple(lines)


def _index_or_length(line: str, found: str) -> int:
    at = line.find(found)
    return len(line) if at < 0 else at
