"""Measurements of written Python code."""

from smog_py.domain import syntax as py


def nesting(body: tuple[py.Stmt, ...]) -> int:
    """Maximum block depth from zero. A match adds a case list and a case body."""
    deepest = 0
    pending: list[tuple[py.Stmt | py.ExceptHandler | py.MatchCase, int]] = [(stmt, 0) for stmt in body]
    while pending:
        node, depth = pending.pop()
        deepest = max(deepest, depth)
        if isinstance(node, (py.ClassDef, py.FunctionDef, py.AsyncFunctionDef)):
            continue
        for child in node.children:
            if isinstance(child, py.ExceptHandler):
                pending.append((child, depth))
            elif (
                isinstance(node, py.If)
                and isinstance(child, py.If)
                and child.span.start.column == node.span.start.column
            ):
                # Aligned branches share a level even though the syntax nests them.
                pending.append((child, depth))
            elif isinstance(child, (py.Stmt, py.MatchCase)):
                pending.append((child, depth + 1))
    return deepest


def complexity(body: tuple[py.Stmt, ...]) -> int:
    """Score one function body, starting at one.

    Count each if, elif, conditional expression and comprehension filter as a condition.
    Loops include each comprehension generator. Each exception handler, multi-case match,
    case guard and explicit await also adds one. Returns and raises carry no discount.
    """
    score = 1
    pending: list[py.SyntaxNode] = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, (py.ClassDef, py.FunctionDef, py.AsyncFunctionDef, py.Lambda)):
            continue
        if isinstance(node, (py.If, py.IfExp, py.For, py.AsyncFor, py.While, py.ExceptHandler, py.Await)):
            score += 1
        elif isinstance(node, py.Comprehension):
            score += 1 + len(node.ifs)
        elif isinstance(node, py.Match):
            score += len(node.cases) > 1
            score += sum(case.guard is not None for case in node.cases)
        pending.extend(node.children)
    return score
