import ast

from smog.domain.paths import CodebasePath
from smog_py.adapters.python_ast.reading import Reading
from smog_py.adapters.python_ast.sources import Source


def test_reusing_the_reader_collects_imports_once_per_traversal() -> None:
    text = "import first\ndef load():\n    import second\n"
    source = Source(CodebasePath("src/app.py"), text)
    tree = ast.parse(text)
    reader = Reading(source)

    flat = reader.module(tree, CodebasePath("."))
    nested = reader.module(tree, CodebasePath("src"))

    assert (flat.name, nested.name) == ("src.app", "app")
    assert flat.imports == nested.imports
    assert [source.file.text_of(statement.span) for statement in nested.imports] == ["import first", "import second"]
