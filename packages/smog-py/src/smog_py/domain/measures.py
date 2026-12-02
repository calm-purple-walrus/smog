"""Measurements of written Python code."""

import ast


def nesting(body: tuple[ast.stmt, ...]) -> int:
    """Maximum block depth from zero. A match adds a case list and a case body."""
    deepest = 0
    pending: list[tuple[ast.stmt | ast.ExceptHandler | ast.match_case, int]] = [(stmt, 0) for stmt in body]
    while pending:
        node, depth = pending.pop()
        deepest = max(deepest, depth)
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ExceptHandler):
                pending.append((child, depth))
            elif isinstance(node, ast.If) and isinstance(child, ast.If) and child.col_offset == node.col_offset:
                # Aligned branches share a level even though the AST nests them.
                pending.append((child, depth))
            elif isinstance(child, (ast.stmt, ast.match_case)):
                pending.append((child, depth + 1))
    return deepest


def complexity(body: tuple[ast.stmt, ...]) -> int:
    """Score one function body, starting at one.

    Count each if, elif, conditional expression and comprehension filter as a condition.
    Loops include each comprehension generator. Each exception handler, multi-case match,
    case guard and explicit await also adds one. Returns and raises carry no discount.
    """
    score = 1
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.Await)):
            score += 1
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
        elif isinstance(node, ast.Match):
            score += len(node.cases) > 1
            score += sum(case.guard is not None for case in node.cases)
        pending.extend(ast.iter_child_nodes(node))
    return score
