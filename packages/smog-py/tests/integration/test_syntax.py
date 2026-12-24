import ast
from pathlib import Path
from typing import assert_type

import loop_policy
import pytest

from smog import Codebase
from smog.domain.paths import CodebasePath
from smog.infrastructure.cli import main
from smog_py import python
from smog_py import syntax as py
from smog_py.adapters.python_ast.sources import Source
from smog_py.adapters.python_ast.syntax import Syntax
from smog_py.domain.places import Span


def test_policy_uses_only_public_views_and_reports_each_call_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text(
        """\
async def run():
    for x in client.send(0):
        café("🌍", client.send(1))
        for y in client.send(2):
            client.send(3)
        else:
            client.send(4)
        def nested(arg=client.send(0)):
            for z in xs: client.send(9)
        async def other(): client.send(0)
        class Local:
            for z in xs: client.send(0)
        fn = lambda: client.send(0)
    else:
        client.send(0)
        async for y in stream: client.send(5)
    while client.send(0):
        client.send(6)
        other.send(0)
""",
        encoding="utf-8",
    )
    project = python(Codebase(tmp_path))
    run, nested, _ = project.functions
    source = project.files[0]
    spans = loop_policy.client_sends_in_loops(run)
    assert [source.text_of(site) for site in spans] == [f"client.send({i})" for i in range(1, 7)]
    assert spans[0].start.column == 19
    assert [source.text_of(site) for site in loop_policy.client_sends_in_loops(nested)] == ["client.send(9)"]
    assert main(["policy", "--full", f"--head={tmp_path}", loop_policy.__file__]) == 0
    output = capsys.readouterr().out
    assert "app.py:3 client.send(1)" in output
    assert "client.send(0)" not in output


def test_views_are_read_only_and_support_typed_fields_and_positional_patterns(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def f():\n    for x in xs: client.send(x)\n")
    codebase = Codebase(tmp_path)
    function = python(codebase).functions[0]
    assert function.body is not None
    (loop,) = function.body.statements
    assert isinstance(loop, py.For)
    assert_type(loop.body, tuple[py.Stmt, ...])
    assert_type(loop.span, Span)
    (stmt,) = loop.body
    assert isinstance(stmt, py.ExprStmt)
    match stmt.value:
        case py.Call(py.Attribute(py.Name("client"), "send")) as call:
            assert_type(call.func, py.Expr)
            assert isinstance(call.func, py.Attribute)
            assert_type(call.func.value, py.Expr)
        case _:
            pytest.fail("expected client.send")
    seen: dict[py.Stmt, int] = {stmt: 1}
    assert seen[loop.body[0]] == 1
    assert isinstance(loop.target, py.Name)
    assert_type(loop.target.id, str)
    assert isinstance(loop.target.ctx, py.Store)
    assert loop.target.children == ()
    assert not hasattr(loop.target.ctx, "span")
    assert not hasattr(loop, "__dict__")
    assert (function.nesting, function.complexity) == (1, 2)
    for field in ("body", "extra"):
        with pytest.raises(AttributeError):
            setattr(loop, field, ())
        with pytest.raises(AttributeError):
            delattr(loop, field)
    assert python(codebase).functions[0].body is function.body
    assert (function.nesting, function.complexity) == (1, 2)
    assert loop.body == (stmt,)


def test_walk_boundaries_optional_fields_and_field_order(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("""\
def f():
    @decorator
    def nested(*, required): return {**required}
    return a if test else b
""")
    body = python(Codebase(tmp_path)).functions[0].body
    assert body is not None
    nested, result = body.statements
    assert isinstance(nested, py.FunctionDef)
    assert tuple(nested.walk()) == (nested,)
    assert nested.args.kw_defaults == (None,)
    assert_type(nested.args.kw_defaults, tuple[py.Expr | None, ...])
    assert not hasattr(nested.args, "span")
    assert [n.id for n in body.walk() if isinstance(n, py.Name)] == ["test", "a", "b"]
    assert tuple(body.walk(stop_at=lambda n: isinstance(n, py.Return))) == (nested, result)
    (mapping,) = [n for n in body.walk(enter_scopes=True) if isinstance(n, py.Dict)]
    assert mapping.keys == (None,)
    assert_type(mapping.keys, tuple[py.Expr | None, ...])
    assert not isinstance(result, py.TemplateStr)


def test_unknown_grammar_variant_keeps_its_family_and_children() -> None:
    class FutureExpr(ast.expr):
        _fields = ("value",)
        value = ast.parse("42", mode="eval").body

    unknown = Syntax(Source(CodebasePath("app.py"), "42\n")).convert(ast.copy_location(FutureExpr(), FutureExpr.value))
    assert type(unknown) is py.Expr
    (child,) = unknown.children
    assert isinstance(child, py.Constant)
    assert child.value == 42


def test_unknown_grammar_family_becomes_a_traversable_node() -> None:
    class FutureFamily(ast.AST):
        _fields = ("value",)
        value = ast.parse("42", mode="eval").body

    unknown = Syntax(Source(CodebasePath("app.py"), "42\n")).convert(FutureFamily())
    assert type(unknown) is py.SyntaxNode
    (child,) = unknown.children
    assert isinstance(child, py.Constant)


def test_subclass_of_a_known_variant_keeps_its_fields() -> None:
    class FutureCall(ast.Call):
        pass

    future = ast.fix_missing_locations(FutureCall(func=ast.Name("f"), args=[ast.Constant(1)], keywords=[]))
    converted = Syntax(Source(CodebasePath("app.py"), "f(1)\n")).convert(future)
    assert isinstance(converted, py.Call)
    assert isinstance(converted.func, py.Name) and converted.func.id == "f"
    assert [type(child) for child in converted.children] == [py.Name, py.Constant]
