import shutil
from pathlib import Path

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.domain.targets import File as SmogFile
from smog.ports import DependencyError
from smog_lean import lean
from smog_lean.adapters.frontend import LeanFrontend
from smog_lean.domain import expressions as e
from smog_lean.domain.comments import CommentKind
from smog_lean.domain.lean import TestKind as GuardKind
from smog_lean.domain.lean import Visibility
from smog_lean.domain.lints import LintScope
from smog_lean.domain.syntax import SyntaxForm

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "workshop"
needs_lake = pytest.mark.skipif(shutil.which("lake") is None, reason="needs Lake and the fixture toolchain")


@pytest.fixture
def project(tmp_path: Path) -> Codebase:
    root = tmp_path / "nested"
    shutil.copytree(FIXTURE, root, ignore=shutil.ignore_patterns(".lake"))
    # Exercise Lean's normalized positions against the exact text read by Python.
    source = root / "src/Demo/Model.lean"
    source.write_bytes(source.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    return Codebase(tmp_path)


@needs_lake
def test_reads_configured_modules_and_written_declarations(project: Codebase):
    model = LeanFrontend().code(project, CodebasePath("nested"), bodies=True)
    assert {m.name for m in model.modules} == {"Demo", "Demo.Model", "Main"}
    (tree,) = model.inductives
    file = model.file(tree.span.file)
    assert file.path == CodebasePath("nested/src/Demo/Model.lean")
    assert tree.path == "Demo.Model::Probe.Tree"
    assert tree.documentation == "A binary tree."
    assert tree.name_span and file.text_of(tree.name_span) == "Tree"
    assert "\r\n" in file.text_of(tree.span)
    assert [b.names for b in tree.binders] == [("α",)]
    assert (tree.parameter_count, tree.index_count, tree.is_recursive) == (1, 0, True)
    assert [(c.name, c.field_count) for c in tree.constructors] == [("leaf", 1), ("fork", 2)]
    (pair,) = model.structures
    assert [f.name for f in pair.fields] == ["x", "y", "total"]
    assert pair.fields[0].written_type is not None
    assert pair.fields[0].written_type is pair.fields[1].written_type
    total = pair.fields[-1]
    assert total.type_span and file.text_of(total.type_span) == "Nat"
    assert total.body_span and file.text_of(total.body_span) == "x + y + extra"
    assert [f.name for f in model.classes[0].fields] == ["point"]
    assert model.instances[0].name_span is None
    assert model.axioms[0].qualified_name == "Probe.proposition"

    defs = {d.name: d for d in model.definitions}
    assert set(defs) == {"«a.b»", "selected", "Count", "wrap", "main"}
    assert defs["«a.b»"].visibility is Visibility.PRIVATE
    assert defs["selected"].keyword == "opaque" and defs["Count"].keyword == "abbrev"
    assert defs["selected"].body_span and file.text_of(defs["selected"].body_span) == "p.point"

    theorems = {t.name: t for t in model.theorems}
    assert [a.name for a in theorems["unwrap"].attributes] == ["simp"]
    theorem = theorems["implicitProof"]
    assert isinstance(theorem.elaborated_type, e.Forall)
    assert "Probe.wrap" in theorem.elaborated_type.used_constants()
    assert theorem.elaborated_body and "Probe.unwrap" in theorem.elaborated_body.used_constants()
    assert theorem.type_span and model.file(theorem.span.file).text_of(theorem.type_span) == "⟪α⟫ = α"


@needs_lake
def test_written_fragments_belong_to_command_trees_on_a_default_read(project: Codebase):
    source = Path(project.folder, "nested/src/Main.lean")
    source.write_bytes(
        "import Demo\r\nopen Probe\r\n"
        "theorem byExact (α : Nat) : ⟪α⟫ = α := by\r\n  exact /- 🦉 -/ unwrap α\r\n"
        "theorem bySimp (α : Nat) : ⟪α⟫ = α := by\r\n  simp\r\n".encode()
    )
    model = lean(project, "nested")
    modules = {m.name: m for m in model.modules}
    main = modules["Main"]
    file = model.file(main.file)
    (direct,) = main.imports
    assert direct.module == "Demo" and file.text_of(direct.span) == "import Demo"
    assert not (direct.is_public or direct.is_meta or direct.import_all)
    assert [i.module for i in modules["Demo"].imports] == ["Demo.Model"]
    assert modules["Demo.Model"].imports == ()
    assert main.header and main.header.span and file.text_of(main.header.span) == "import Demo"
    assert [c.kind for c in main.commands] == [
        "Lean.Parser.Command.open",
        "Lean.Parser.Command.declaration",
        "Lean.Parser.Command.declaration",
    ]
    theorems = [t for t in model.theorems if t.module == main.name]
    for theorem, command, source_body in zip(
        theorems, main.commands[1:], ["by\r\n  exact /- 🦉 -/ unwrap α", "by\r\n  simp"], strict=True
    ):
        body, typ = theorem.written_body, theorem.written_type
        assert body and body.kind == "Lean.Parser.Term.byTactic" and theorem.elaborated_body is None
        assert body.span == theorem.body_span and body.span and file.text_of(body.span) == source_body
        assert typ and typ.span == theorem.type_span and typ.span and file.text_of(typ.span) == "⟪α⟫ = α"
        assert any(n is body for n in command.descendants())
        assert any(n is typ for n in command.descendants())
        (notation,) = (n for n in typ.descendants() if n.kind == "Probe.«term⟪_⟫»")
        assert [(n.form, n.token) for n in notation.children] == [
            (SyntaxForm.ATOM, "⟪"),
            (SyntaxForm.IDENT, "α"),
            (SyntaxForm.ATOM, "⟫"),
        ]
    simp_body = theorems[-1].written_body
    assert simp_body
    # The tactic, its token and several syntax wrappers all cover the same three characters.
    same_text = [n for n in simp_body.descendants() if n.span and file.text_of(n.span) == "simp"]
    assert len({id(n) for n in same_text}) == len(same_text)
    assert any(n.kind == "Lean.Parser.Tactic.simp" for n in same_text)
    assert same_text[-1].form == SyntaxForm.ATOM


@needs_lake
def test_written_references_resolve_global_identifier_uses(project: Codebase):
    root = Path(project.folder, "nested/src")
    (root / "Demo.lean").write_text("""import Demo.Model
macro "autoUnwrap" : term => `(Probe.unwrap)
macro "forward" t:ident : term => `($t)
""")
    source = (
        "import Demo\n"
        "open Probe\n"
        "theorem explicitProof (α : Nat) : ⟪α⟫ = α := by exact /- 🦉 -/ unwrap α\n"
        "theorem implicitProof (α : Nat) : ⟪α⟫ = α := by simp\n"
        "def shadowed (unwrap : Nat) := unwrap\n"
        "example := autoUnwrap\n"
        "example := forward unwrap\n"
        "private def «local.name» := 0\n"
        "def twice := «local.name» + «local.name»\n"
        "def opt : Option Nat := .some twice\n"
    )
    (root / "Main.lean").write_bytes(source.replace("\n", "\r\n").encode())
    model = lean(project, "nested")
    modules = {m.name: m for m in model.modules}
    main = modules["Main"]
    file = model.file(main.file)
    refs = main.references
    places = [(r.span.start.line, r.span.start.column) for r in refs]
    assert places == sorted(places)
    assert len(refs) == len(set(refs))

    calls = [r for r in refs if r.target == "Probe.unwrap"]
    assert [(r.module, r.span.start.line, file.text_of(r.span)) for r in calls] == [
        ("Demo.Model", 3, "unwrap"),
        ("Demo.Model", 7, "unwrap"),
    ]
    assert calls[0].span.start.column == source.splitlines()[2].index("unwrap") + 1
    assert [file.text_of(r.span) for r in refs if r.span.start.line == 5] == ["Nat"]
    assert all(r.span.start.line != 6 for r in refs)
    private = next(d for d in model.definitions if d.name == "«local.name»")
    assert [(r.module, file.text_of(r.span)) for r in refs if r.target == private.qualified_name] == [
        ("Main", "«local.name»"),
        ("Main", "«local.name»"),
    ]
    assert any(r.target == "Nat" and r.module.startswith("Init.") and file.text_of(r.span) == "Nat" for r in refs)
    (ctor,) = [r for r in refs if r.target == "Option.some"]
    assert file.text_of(ctor.span) == ".some"
    names = {d.name_span for d in main.declarations}
    assert all(r.span not in names for r in refs)
    library = modules["Demo.Model"]
    (field,) = [r for r in library.references if r.target == "Probe.Pointed.point"]
    assert field.module == library.name and model.file(library.file).text_of(field.span) == "point"


@needs_lake
def test_discovers_written_guard_commands_in_module_and_source_order(project: Codebase):
    root = Path(project.folder, "nested/src")
    source = (FIXTURE.parent / "GuardTests.lean").read_text()
    (root / "Main.lean").write_bytes(source.replace("\n", "\r\n").encode())
    (root / "Demo.lean").write_text(
        "import Demo.Model\n"
        "#guard_msgs in\n#guard true\n"
        "#guard_msgs (drop error) in\ndef Nat := 42\n"
        "#guard_msgs in\ndef visible := 1\n"
    )
    model = lean(project, "nested")
    modules = {m.name: m for m in model.modules}
    main = modules["Main"]
    file = model.file(main.file)
    guard, messages = main.tests
    assert (guard.kind, messages.kind) == (GuardKind.GUARD, GuardKind.GUARD_MSGS)
    assert file.text_of(guard.span) == "#guard 1 + 1 == 2"
    assert file.text_of(messages.span) == "/-- info: 3 -/\r\n#guard_msgs in\r\n#eval 1 + 2"
    for test in main.tests:
        assert test.module == "Main" and test.place.file == main.file
        line = file.line_texts[test.place.line - 1]
        assert line[test.place.column - 1 :].startswith(test.kind.value)

    demo = modules["Demo"]
    assert [t.kind for t in demo.tests] == [
        GuardKind.GUARD_MSGS,
        GuardKind.GUARD,
        GuardKind.GUARD_MSGS,
        GuardKind.GUARD_MSGS,
    ]
    assert demo.tests[0].span.contains(demo.tests[1].span)
    assert [d.name for d in demo.declarations] == ["visible"]
    assert modules["Demo.Model"].tests == ()
    assert model.tests == tuple(t for module in model.modules for t in module.tests)
    assert model.tests_in(file) == main.tests
    assert model.tests_in(SmogFile(demo.file, "")) == demo.tests


@needs_lake
def test_written_linter_settings_and_their_scope(project: Codebase):
    root = Path(project.folder, "nested/src")
    source = (FIXTURE.parent / "LintScopes.lean").read_text()
    (root / "Main.lean").write_bytes(source.replace("\n", "\r\n").encode())
    model = lean(project, "nested")
    module = next(m for m in model.modules if m.name == "Main")
    file = model.file(module.file)
    all_off, ns_off, section_on, once_off, file_off, file_on, term_off, tactic_off = module.lint_settings
    assert all_off.option == "linter.all"
    unused = "linter.unusedVariables"
    assert all(s.option == unused for s in module.lint_settings[1:])
    assert [s.scope_kind for s in module.lint_settings] == [
        LintScope.FILE,
        LintScope.SECTION,
        LintScope.SECTION,
        LintScope.COMMAND,
        LintScope.FILE,
        LintScope.FILE,
        LintScope.TERM,
        LintScope.TACTIC,
    ]
    assert model.suppressions_in(file) == (all_off, ns_off, once_off, file_off, term_off, tactic_off)
    assert all(file.text_of(s.span) == f"set_option {s.option} {str(s.value).lower()}" for s in module.lint_settings)
    assert file.text_of(once_off.scope) == "#guard_msgs in\r\ndef once (x : Nat) := 0"
    assert file.text_of(term_off.scope) == "(0 : Nat)"
    assert file.text_of(tactic_off.scope) == "skip"

    active = {d.name: module.lint_settings_at(d.place) for d in module.declarations}
    assert active["before"] == active["afterNamespace"] == (all_off,)
    assert active["quiet"] == active["restored"] == (all_off, ns_off)
    assert active["loud"] == active["afterOnce"] == (all_off, section_on)
    assert active["once"] == (all_off, once_off)
    assert active["disabled"] == (all_off, file_off)
    assert active["enabled"] == active["termLocal"] == active["tacticLocal"] == (all_off, file_on)
    for local in (term_off, tactic_off):
        assert module.lint_settings_at(local.scope.start) == (all_off, local)
        assert module.lint_settings_at(local.scope.end) == (all_off, file_on)
    assert model.suppressions_in(SmogFile(file.path, "")) == model.suppressions_in(file)
    assert all(m.lint_settings == () for m in model.modules if m != module)


@needs_lake
def test_file_comments_preserve_exact_written_text(project: Codebase):
    root = Path(project.folder, "nested/src")
    (root / "Demo.lean").write_text("-- alone at EOF")
    source = (
        "-- before imports\r\n"
        "import Demo -- after import\r\n"
        "/-! Module docs with `--` inside. -/\r\n"
        "/-- Declaration docs. -/ /- between -/\r\n"
        'def «a--b» := "λ -- /-! fake -/" -- after λ\r\n'
        'def raw := r#"a " /- still a string -/ "--"#\r\n'
        "def n := /- outer 🦉\r\n   /- inner -/ end -/ 1/- first -//- second -/\r\n"
        "-- at EOF"
    )
    (root / "Main.lean").write_bytes(source.encode())
    model = lean(project, "nested")
    files = {m.name: model.file(m.file) for m in model.modules}
    file = files["Main"]
    assert [(c.kind, c.text) for c in file.comments] == [
        (CommentKind.LINE, "-- before imports"),
        (CommentKind.LINE, "-- after import"),
        (CommentKind.MODULE_DOC, "/-! Module docs with `--` inside. -/"),
        (CommentKind.DECLARATION_DOC, "/-- Declaration docs. -/"),
        (CommentKind.BLOCK, "/- between -/"),
        (CommentKind.LINE, "-- after λ"),
        (CommentKind.BLOCK, "/- outer 🦉\r\n   /- inner -/ end -/"),
        (CommentKind.BLOCK, "/- first -/"),
        (CommentKind.BLOCK, "/- second -/"),
        (CommentKind.LINE, "-- at EOF"),
    ]
    assert all(file.text_of(c.span) == c.text for c in file.comments)
    after = file.comments[5].span.start
    assert (after.line, after.column) == (5, source.splitlines()[4].index("-- after λ") + 1)
    (alone,) = files["Demo"].comments
    assert alone.kind is CommentKind.LINE and alone.text == "-- alone at EOF"


@needs_lake
def test_reads_types_by_default_and_reports_elaboration_errors(project: Codebase):
    model = LeanFrontend().code(project, CodebasePath("nested"))
    assert all(d.elaborated_type and d.elaborated_body is None for d in model.declarations)
    source = Path(project.folder, "nested/src/Main.lean")
    # Lake sets autoImplicit to false, so this otherwise valid implicit parameter is an error.
    source.write_text("import Demo\ndef bad (x : Undeclared) := x\n", encoding="utf-8")
    with pytest.raises(DependencyError, match="Undeclared"):
        LeanFrontend().code(project, CodebasePath("nested"))


def test_missing_lake_is_a_dependency_error(project: Codebase, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(DependencyError, match="lake"):
        LeanFrontend().code(project, CodebasePath("nested"))


@needs_lake
def test_lean_lakefile_and_module_system(tmp_path: Path):
    shutil.copy(FIXTURE / "lean-toolchain", tmp_path)
    (tmp_path / "lakefile.lean").write_text(
        "import Lake\nopen Lake DSL\npackage probe\n@[default_target] lean_lib Real\n"
    )
    (tmp_path / "Real.lean").write_text(
        "module\n"
        "public import Init.Data.Option.Basic\n"
        "meta import Init.Data.List.Basic\n"
        "import all Init.Data.Nat.Basic\n"
        "public meta import /- 🦉 -/ «Init».Data.Option.Basic -- repeated\n"
        "public section\nnamespace Ex\n"
        "partial def spin (n : Nat) : Nat := spin n\n"
        "mutual\n  inductive A where\n  | mk : B → A\n  inductive B where\n  | mk : A → B\nend\n"
        "protected theorem ok : True := by trivial\nend Ex\n"
    )
    project = LeanFrontend().code(Codebase(tmp_path), CodebasePath("."))
    (module,) = project.modules
    file = project.file(module.file)
    assert [(i.module, i.is_public, i.is_meta, i.import_all) for i in module.imports] == [
        ("Init.Data.Option.Basic", True, False, False),
        ("Init.Data.List.Basic", False, True, False),
        ("Init.Data.Nat.Basic", False, False, True),
        ("Init.Data.Option.Basic", True, True, False),
    ]
    assert [file.text_of(i.span) for i in module.imports] == [
        "public import Init.Data.Option.Basic",
        "meta import Init.Data.List.Basic",
        "import all Init.Data.Nat.Basic",
        "public meta import /- 🦉 -/ «Init».Data.Option.Basic",
    ]
    assert [d.qualified_name for d in project.definitions] == ["Ex.spin"]
    assert project.theorems[0].is_protected
    assert [c.qualified_name for c in project.constructors] == ["Ex.A.mk", "Ex.B.mk"]


@needs_lake
def test_deep_proof_preserves_shared_subterms(tmp_path: Path) -> None:
    shutil.copy(FIXTURE / "lean-toolchain", tmp_path)
    (tmp_path / "lakefile.toml").write_text('name = "probe"\n[[lean_lib]]\nname = "DeepProof"\n')
    shutil.copy(FIXTURE.parent / "DeepProof.lean", tmp_path)
    project = lean(Codebase(tmp_path), bodies=True)
    proof = next(t.elaborated_body for t in project.theorems if t.name == "deep")
    assert isinstance(proof, e.App) and isinstance(proof.function, e.App)
    assert proof.function.argument is proof.argument
    assert proof.used_constants() == {"True.intro", "keepTrue", "keepBoth"}
    uses = (node.name for node in proof.argument.descendants() if isinstance(node, e.Const))
    assert sum(name == "keepTrue" for name in uses) == 1200
