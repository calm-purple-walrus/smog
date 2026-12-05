import subprocess
from pathlib import Path

import pytest
from loop_policy import awaits_in_loops

from smog import files
from smog.domain.codebase import Codebase
from smog.domain.files import Files
from smog.domain.paths import CodebasePath
from smog.domain.targets import File
from smog.ports import DependencyError
from smog_py import python
from smog_py.adapters.python_ast import PythonAst
from smog_py.domain.functions import ParameterKind
from smog_py.domain.places import Place, Span, TokenKind
from smog_py.domain.python import ClassKeyword, ImportedName
from smog_py.domain.types import TypeParameterKind


def test_await_sites_follow_lexical_loop_bodies_in_source_order(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("""\
async def run():
    for x in await items():
        consume(await first(), await second())
        while await ready():
            await work()
        else:
            await idle()
        async def inner():
            await outside()
            while ready:
                await inside()
        class Local:
            async def method(self):
                await outside()
    else:
        await done()
        async for y in stream:
            await visit(y)
    while await check():
        break
    return [await fetch(x) for x in xs]
""")
    project = python(Codebase(tmp_path))
    (file,) = project.files
    run, inner, method = project.functions
    assert [file.text_of(site) for site in awaits_in_loops(run)] == [
        "await first()",
        "await second()",
        "await ready()",
        "await work()",
        "await idle()",
        "await visit(y)",
    ]
    assert [file.text_of(site) for site in awaits_in_loops(inner)] == ["await inside()"]
    assert awaits_in_loops(method) == []


def test_await_sites_have_character_columns_and_multiline_source(tmp_path: Path) -> None:
    text = 'async def f():\r\n    while ready:\r\n        café("🌍", await fetch(\r\n            "é"))\r\n'
    (tmp_path / "app.py").write_bytes(text.encode("utf-8"))
    project = python(Codebase(tmp_path))
    (site,) = awaits_in_loops(project.functions[0])
    assert site == Span(Place(site.file, 3, 19), Place(site.file, 4, 17))
    assert project.file(site.file).text_of(site) == 'await fetch(\r\n            "é")'


def test_complexity_counts_branches_and_expressions_in_their_own_scope(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("""\
def filtered(xs): return [x for x in xs if x > 0]
def pairs(xs): return ((x, y) for x in xs if x for y in x if y if y > 0)
def branches(x):
    if x: return 1
    elif x is None: raise ValueError
    else: return 2 if ready else 3
def single(x):
    match x:
        case _ if ready: pass
def multiple(x):
    match x:
        case 1 if ready: pass
        case 2 if other: pass
        case _: pass
async def fetch(xs):
    async for x in xs:
        try: await x
        except* ValueError: pass
        except* TypeError: pass
        finally: pass
def outer():
    with resource:
        fn = lambda x: x if x else 0
        class Local:
            if enabled: flag = True
            def method(self):
                while ready: break
        def inner():
            for x in xs:
                try: run(x)
                except Exception: raise
        return fn and inner or Local
""")
    project = python(Codebase(tmp_path))
    assert {f.name: f.complexity for f in project.functions} == {
        "filtered": 3,
        "pairs": 6,
        "branches": 4,
        "single": 2,
        "multiple": 4,
        "fetch": 5,
        "outer": 1,
        "method": 2,
        "inner": 3,
    }
    assert project.functions[0].nesting == 0


def test_guard_clauses_reduce_nesting_without_a_complexity_discount(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("""\
def nested(a, b):
    if a:
        if b: return True
    return False
def guards(a, b):
    if not a: return False
    if not b: return False
    return True
""")
    nested, guards = python(Codebase(tmp_path)).functions
    assert nested.complexity == guards.complexity == 3
    assert (nested.nesting, guards.nesting) == (2, 1)


def test_nesting_counts_written_blocks_within_each_function(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("""\
def flat(xs): return [x if x else 0 for x in xs if x]

def branches(x):
    if x == 1: pass
    elif x == 2: pass
    elif x == 3: pass
    else: pass

def nested_else(x):
    if x: pass
    else:
        if x is None: pass

def handlers():
    try: pass
    except ValueError: pass
    else: pass
    finally: pass

async def loops(xs):
    async for x in xs:
        async with x:
            try: pass
            except* ValueError:
                if x: pass
    else: pass

def outer():
    class Local:
        def method(self):
            match self:
                case _:
                    if self: pass
    def inner():
        while True:
            if ready: break
""")
    project = python(Codebase(tmp_path))
    assert {f.name: f.nesting for f in project.functions} == {
        "flat": 0,
        "branches": 1,
        "nested_else": 2,
        "handlers": 1,
        "loops": 4,
        "outer": 0,
        "method": 3,
        "inner": 2,
    }


def test_physical_code_lines_include_headers_and_docstrings(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        'import os\n\n@trace\ndef f(\n    x,\n):\n    """First\n\n    last."""\n    # note\n    return x  # inline\n'
    )
    project = python(Codebase(tmp_path))
    (source,) = project.files
    (function,) = project.functions
    assert source.code_lines() == {1, 3, 4, 5, 6, 7, 8, 9, 11}
    assert source.blank_lines == frozenset({2})
    assert source.code_lines(excluding=(function.span,)) == {1}
    assert project.lines_of_code(source) == 9
    assert project.lines_of_code(function.span) == 8
    assert project.lines_of(function) == 1
    assert project.lines_of_code(source.comments[-1].span) == 0


def test_body_length_handles_inline_docstrings_and_decorated_nested_definitions(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        'def only(): ""\n'
        'async def inline(): """two\nlines"""; return 1\n'
        "def outer():\n"
        "    @trace\n"
        "    def inner():\n"
        '        "inner documentation"\n'
        "        return 1\n"
        "    # comment\n"
        "    return inner()\n"
        "def plain(): pass\n"
    )
    project = python(Codebase(tmp_path))
    assert [(f.name, project.lines_of(f)) for f in project.functions] == [
        ("only", 0),
        ("inline", 1),
        ("outer", 5),
        ("inner", 1),
        ("plain", 1),
    ]


def test_source_inspection_preserves_encoding_line_endings_and_comments(tmp_path: Path) -> None:
    declaration = '@trace(\r\n    "é",  # décor\r\n)\rdef café():\n    return """# literal\r\né"""'
    text = "# coding: latin-1\r\n" + declaration + "  # fin"
    (tmp_path / "app.py").write_bytes(text.encode("latin-1"))
    (tmp_path / "empty.py").touch()
    codebase = Codebase(tmp_path)
    project = python(codebase)
    source, empty = project.files
    (function,) = project.functions
    assert project.file(function.span.file) is source
    assert source.text == text
    assert source.text_of(function.span) == declaration
    assert function.decorators == ('trace(\r\n    "é",  # décor\r\n)',)
    assert empty.tokens == empty.comments == ()
    assert [c.text for c in source.comments] == ["# coding: latin-1", "# décor", "# fin"]
    assert all(source.text_of(c.span) == c.text for c in source.comments)
    assert project.comments_in(next(iter(files(codebase)))) == source.comments
    tokens = [(t.kind, source.text_of(t.span)) for t in source.tokens_in(function.span)]
    assert tokens[0] == (TokenKind.PUNCTUATION, "@")
    assert (TokenKind.KEYWORD, "def") in tokens
    assert (TokenKind.IDENTIFIER, "café") in tokens
    assert tokens[-1] == (TokenKind.LITERAL, '"""# literal\r\né"""')
    assert all(not value.startswith("#") for _, value in tokens)


def test_interpolated_strings_keep_escaped_braces_and_embedded_code(tmp_path: Path) -> None:
    text = 'f"é{{{value:}}}"'
    (tmp_path / "app.py").write_text(text, encoding="utf-8")
    (source,) = python(Codebase(tmp_path)).files
    assert "".join(source.text_of(t.span) for t in source.tokens) == text
    assert [source.text_of(t.span) for t in source.tokens if t.kind is TokenKind.IDENTIFIER] == ["value"]


def test_function_signatures_keep_parameter_order_and_written_expressions(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "async def f(a, é: 'T' = None, /, b=(\n"
        "    0x10 +  2\n"
        "), *args: str, c, d=None, **kw) -> (list['T'] | None): pass\n"
        "def g(*, x: None): pass\n",
        encoding="utf-8",
    )
    f, g = python(Codebase(tmp_path)).functions
    assert [(p.name, p.kind, p.annotation, p.default) for p in f.parameters] == [
        ("a", ParameterKind.POSITIONAL_ONLY, None, None),
        ("é", ParameterKind.POSITIONAL_ONLY, "'T'", "None"),
        ("b", ParameterKind.POSITIONAL_OR_KEYWORD, None, "(\n    0x10 +  2\n)"),
        ("args", ParameterKind.VAR_POSITIONAL, "str", None),
        ("c", ParameterKind.KEYWORD_ONLY, None, None),
        ("d", ParameterKind.KEYWORD_ONLY, None, "None"),
        ("kw", ParameterKind.VAR_KEYWORD, None, None),
    ]
    assert f.parameters[2].span.end == Place(f.span.file, 3, 2)
    assert f.parameters[3].span.start == Place(f.span.file, 3, 4)
    assert f.returns == "(list['T'] | None)"
    assert g.returns is None
    assert g.parameters[0].kind is ParameterKind.KEYWORD_ONLY
    assert g.parameters[0].annotation == "None"


def test_class_headers_and_inline_type_parameters(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "class C[T: (int, str) = int](Base[T], *others, metaclass=Meta, **options):\n"
        "    def f[*Ts, **P](self, *args: *Ts) -> None: pass\n"
        "class D[T]((C[T])): pass\n"
    )
    project = python(Codebase(tmp_path))
    c, d = project.classes
    assert c.bases == ("Base[T]", "*others")
    assert c.keywords == (ClassKeyword("metaclass", "Meta"), ClassKeyword(None, "options"))
    (t,) = c.type_parameters
    assert (t.name, t.kind, t.bound, t.default) == ("T", TypeParameterKind.TYPE_VAR, "(int, str)", "int")
    assert d.bases == ("(C[T])",)
    (method,) = project.methods_of(c)
    assert [(p.name, p.kind) for p in method.type_parameters] == [
        ("Ts", TypeParameterKind.TYPE_VAR_TUPLE),
        ("P", TypeParameterKind.PARAM_SPEC),
    ]
    assert method.parameters[0].name == "self"
    assert method.parameters[1].annotation == "*Ts"
    assert method.returns == "None"


def test_public_reader_populates_classes_methods_and_local_definitions(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    code = '''@registered
class Player:
    """A player."""
    @(
        trace("é")
    )
    @staticmethod
    async def run():
        """Run once."""
        if ready:
            def helper():
                import tools
        class Local: pass
        return "é"
def run(): pass
'''
    source.write_text(code, encoding="utf-8")
    project = python(Codebase(tmp_path))
    (module,) = project.modules
    player, local = project.classes
    run, helper, free = project.functions
    assert module.items == (player, free)
    assert player.documentation == "A player."
    assert player.decorators == ("registered",)
    assert player.place == Place(module.file, 2, 7)
    assert project.methods_of(player) == (run,)
    assert run.items == (helper, local)
    assert project.owner_of(helper) is run
    assert project.owner_of(local) is run
    assert project.owner_of(run) is player
    assert project.owner_of(player) is module
    assert project.module_of(helper) is module
    assert run.is_async and not free.is_async
    assert run.documentation == "Run once."
    assert run.decorators == ('(\n        trace("é")\n    )', "staticmethod")
    assert run.place == Place(module.file, 8, 15)
    assert run.span == Span(Place(module.file, 4, 5), Place(module.file, 14, 19))
    assert helper.path == "app.py::Player::run::helper"
    assert project.import_references[0].requested == "tools"

    source.write_text("\n\n" + code, encoding="utf-8")
    shifted = python(Codebase(tmp_path))
    assert shifted.classes == project.classes
    assert shifted.functions == project.functions
    assert shifted.methods_of(player)[0].place.line == 10
    assert shifted.owner_of(helper) is shifted.functions[0]
    assert shifted.module_of(local) is shifted.modules[0]


def test_repeated_names_in_branches_and_accessors_share_lexical_scope(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "try:\n"
        "    class C: pass\n"
        "except Exception:\n"
        "    class C:\n"
        "        @property\n"
        "        def value(self): pass\n"
        "        @value.setter\n"
        "        def value(self, x): pass\n"
        "match key:\n"
        "    case 1:\n"
        "        def C(): pass\n"
    )
    project = python(Codebase(tmp_path))
    assert [item.path for item in project.modules[0].items] == ["app.py::C", "app.py::C#2", "app.py::C#3"]
    getter, setter = project.methods_of(project.classes[1])
    assert getter.path == "app.py::C#2::value"
    assert setter.path == "app.py::C#2::value#2"
    assert setter.decorators == ("value.setter",)


def test_continued_header_and_unicode_name(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("async def \\\n    café(): pass\n", encoding="utf-8")
    (function,) = python(Codebase(tmp_path)).functions
    assert function.name == "café"
    assert function.place == Place(CodebasePath("app.py"), 2, 5)
    assert function.span.end == Place(CodebasePath("app.py"), 2, 17)


def test_imports_in_source_order_across_scopes(tmp_path: Path) -> None:
    package = tmp_path / "app"
    package.mkdir()
    (package / "helpers.py").touch()
    (package / "__init__.py").write_text(
        "def load():\n"
        "    from . import (\n"
        "        helpers as h,\n"
        "    )\n"
        "if TYPE_CHECKING:\n"
        "    import os.path as p, sys\n"
        "from ..other import *\n"
        "raise RuntimeError('source must never run')\n"
    )
    project = python(Codebase(tmp_path))
    initializer, helpers = project.modules
    relative, direct, star = initializer.imports
    assert relative.span == Span(Place(initializer.file, 2, 5), Place(initializer.file, 4, 6))
    assert relative.from_module == "."
    assert relative.names == (ImportedName("helpers", "h"),)
    assert direct.from_module is None
    assert direct.names == (ImportedName("os.path", "p"), ImportedName("sys"))
    assert star.from_module == "..other"
    assert star.names == (ImportedName("*"),)
    assert project.import_references[0].possible_submodules == (helpers,)


def test_encoding_cookie_and_character_columns(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_bytes("# coding: latin-1\r\né = 1; import café\r\n".encode("latin-1"))
    (tmp_path / "outside_inventory.py").write_text("import ?")
    inventory = Files([File("main.py", "")])
    (module,) = PythonAst().code(Codebase(tmp_path), inventory, (CodebasePath("."),)).modules
    (statement,) = module.imports
    assert statement.names == (ImportedName("café"),)
    assert statement.span == Span(Place(module.file, 2, 8), Place(module.file, 2, 19))


def test_respects_git_inventory_and_uses_the_most_specific_root(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\n")
    src = tmp_path / "project" / "src"
    src.mkdir(parents=True)
    (src / "main.py").touch()
    (src / "ignored.py").write_text("import ?")
    (src / "notes.txt").write_text("import ?")
    (tmp_path / "outside.py").write_text("import ?")
    roots = ("project", "project/src")
    (module,) = python(Codebase(tmp_path), roots).modules
    assert module.name == "main"
    assert module.file == CodebasePath("project/src/main.py")
    assert module.source_root == CodebasePath(roots[1])


def test_syntax_error_identifies_the_location_and_allows_retry(tmp_path: Path) -> None:
    source = tmp_path / "broken.py"
    source.write_text("import sys\nimport ?\n")
    codebase = Codebase(tmp_path)
    with pytest.raises(DependencyError, match=r"broken\.py:2:8:"):
        python(codebase)
    source.write_text("import os\n")
    (reference,) = python(codebase).import_references
    assert reference.requested == "os"


def test_invalid_encoding_fails_the_read(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_bytes(b"# coding: ascii\n# \xff\n")
    with pytest.raises(DependencyError, match=r"bad\.py"):
        python(Codebase(tmp_path))
