"""Run with smog policy --head=PATH packages/smog-py/examples/loop_policy.py."""

from collections.abc import Iterator

from smog import Codebase, Warn, policy
from smog_py import python
from smog_py import syntax as py
from smog_py.domain.places import Span
from smog_py.domain.python import Function


def in_loop_bodies(function: Function) -> Iterator[py.SyntaxNode]:
    """Visit each loop body once, including headers and else clauses of loops nested inside it."""
    if function.body is None:
        return
    pending = list(reversed(function.body.statements))
    while pending:
        statement = pending.pop()
        for node in statement.walk(stop_at=lambda n: isinstance(n, (py.For, py.AsyncFor, py.While))):
            if isinstance(node, (py.For, py.AsyncFor, py.While)):
                for child in node.body:
                    yield from child.walk()
                pending.extend(reversed(node.orelse))


def awaits_in_loops(function: Function) -> list[Span]:
    sites = [node.span for node in in_loop_bodies(function) if isinstance(node, py.Await)]
    return sorted(sites, key=lambda span: (span.start.line, span.start.column))


def client_sends_in_loops(function: Function) -> list[Span]:
    sites: list[Span] = []
    for node in in_loop_bodies(function):
        match node:
            case py.Call(func=py.Attribute(value=py.Name(id="client"), attr="send")):
                sites.append(node.span)
            case _:
                pass
    return sorted(sites, key=lambda span: (span.start.line, span.start.column))


@policy
def loop_operations(codebase: Codebase) -> Iterator[Warn]:
    project = python(codebase)
    for function in project.functions:
        for site in (*awaits_in_loops(function), *client_sends_in_loops(function)):
            yield Warn(function, f"{site} {project.file(site.file).text_of(site)}")
