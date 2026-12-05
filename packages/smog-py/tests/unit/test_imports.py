import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_py.domain.places import Place, Span
from smog_py.domain.python import Import, ImportedName, Module, Python, import_references


def line_span(file: CodebasePath, line: int, end_column: int) -> Span:
    return Span(Place(file, line), Place(file, line, end_column))


def test_identity_survives_changes_to_imports_and_source_root() -> None:
    path = CodebasePath("src/app/main.py")
    before = Module(path)
    statement = Import(line_span(path, 20, 10), (ImportedName("os"),))
    after = Module(path, CodebasePath("src"), (statement,))
    assert before.name == "src.app.main"
    assert after.name == "app.main"
    assert {before: 1}[after] == 1
    with pytest.raises(DomainError):
        list(import_references([before, after]))


def test_relative_import_in_namespace_package() -> None:
    path = CodebasePath("app/main.py")
    statement = Import(line_span(path, 1, 22), (ImportedName("helpers"),), from_module=".")
    main = Module(path, imports=(statement,))
    helpers = Module(CodebasePath("app/helpers.py"))
    (ref,) = import_references([main, helpers])
    assert ref.source is main
    assert ref.statement is statement
    assert ref.requested == "app"
    assert ref.matches == ()
    assert ref.possible_submodules == (helpers,)


def test_from_import_distinguishes_the_package_from_a_possible_submodule() -> None:
    path = CodebasePath("main.py")
    statement = Import(line_span(path, 1, 24), (ImportedName("helpers"),), from_module="app")
    script = Module(path, imports=(statement,))
    package = Module(CodebasePath("app/__init__.py"))
    helpers = Module(CodebasePath("app/helpers.py"))
    (ref,) = import_references([script, package, helpers])
    assert ref.matches == (package,)
    assert ref.possible_submodules == (helpers,)


def test_relative_import_from_package_initializer_and_beyond_root() -> None:
    path = CodebasePath("app/sub/__init__.py")
    span = line_span(path, 1, 17)
    star = Import(span, (ImportedName("*"),), from_module="..")
    invalid = Import(line_span(path, 2, 18), star.names, from_module="...")
    sub = Module(path, imports=(star, invalid))
    parent = Module(CodebasePath("app/__init__.py"))
    valid, unresolved = import_references([sub, parent])
    assert sub.name == sub.package == "app.sub"
    assert valid.matches == (parent,)
    assert valid.possible_submodules == ()
    assert unresolved.requested is None
    assert unresolved.statement is invalid


def test_direct_import_keeps_alias_missing_name_and_duplicate_matches() -> None:
    path = CodebasePath("run-script.py")
    statement = Import(line_span(path, 1, 27), (ImportedName("tools", "t"), ImportedName("missing")))
    script = Module(path, imports=(statement,))
    first = Module(CodebasePath("one/tools.py"), CodebasePath("one"))
    second = Module(CodebasePath("two/tools.py"), CodebasePath("two"))
    tools, missing = import_references([second, script, first])
    assert script.name is None
    assert tools.imported.alias == "t"
    assert tools.matches == (first, second)
    assert missing.requested == "missing"
    assert missing.matches == ()


def test_rejects_invalid_locations() -> None:
    with pytest.raises(DomainError):
        Module(CodebasePath("app/main.py"), CodebasePath("src"))
    with pytest.raises(DomainError):
        statement = Import(line_span(CodebasePath("other.py"), 1, 10), (ImportedName("os"),))
        Module(CodebasePath("main.py"), imports=(statement,))


def test_ambiguous_matches_stay_visible_without_choosing_a_root() -> None:
    path = CodebasePath("main.py")
    direct = Import(line_span(path, 1, 19), (ImportedName("app.helpers"),))
    possible = Import(line_span(path, 2, 24), (ImportedName("helpers"),), from_module="app")
    main = Module(path, imports=(direct, possible))
    first = Module(CodebasePath("one/app/helpers.py"), CodebasePath("one"))
    second = Module(CodebasePath("two/app/helpers.py"), CodebasePath("two"))
    project = Python(modules=(second, main, first))
    references = project.import_references
    explicit, candidate = references
    assert explicit.matches == candidate.possible_submodules == (first, second)
    assert project.import_references is references
