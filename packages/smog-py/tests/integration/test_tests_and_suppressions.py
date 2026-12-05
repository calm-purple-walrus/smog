from pathlib import Path
from unittest.mock import patch

from smog import Codebase, files
from smog_py import python
from smog_py import syntax as py


def test_suppression_sites_and_codes_are_read_from_comments_only(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "#!/usr/bin/python\n# type: ignore\n# ruff: noqa: F401\n"
        'text = "# noqa"\n'
        "é = 1  # type: ignore[arg-type, assignment]  # NOQA: E741, F841  # reason\n"
        "x = 1  # noqa\n"
        "# type: ignored\n# noqabc\n# noqa: invalid\n# type: ignore[unfinished\n"
        "# type: ignore\n",
        encoding="utf-8",
    )
    codebase = Codebase(tmp_path)
    project = python(codebase)
    (source,) = project.files
    sites = project.suppressions_in(next(iter(files(codebase))))
    assert sites is source.suppressions
    assert [(s.kind, s.lints, s.file_wide) for s in sites] == [
        ("type: ignore", (), True),
        ("noqa", ("F401",), True),
        ("type: ignore", ("arg-type", "assignment"), False),
        ("noqa", ("E741", "F841"), False),
        ("noqa", (), False),
        ("type: ignore", (), False),
    ]
    assert sites[2].place.column == 8
    assert source.text_of(sites[2].span) == "# type: ignore[arg-type, assignment]"
    assert source.text_of(sites[3].span) == "# NOQA: E741, F841"


def test_static_tests_include_cases_and_class_marks_without_executing_code(tmp_path: Path) -> None:
    (tmp_path / "test_app.py").write_text("""\
raise RuntimeError("must never execute")
def test_first():
    def test_local(): pass
@pytest.mark.parametrize("x", [1, 2])
@pytest.mark.skip(reason="offline")
class TestService:
    @pytest.mark.parametrize(argnames="y", argvalues=(1, 2, 3))
    async def test_send(self, x, y): pass
    def helper(self): pass
class Service:
    def test_helper(self): pass
class TestWithConstructor:
    def __init__(self): pass
    def test_helper(self): pass
class Cases(unittest.TestCase):
    @unittest.skip("reason")
    def test_case(self): pass
@pytest.fixture
def test_data(): pass
@pytest.mark.skipif(flag, reason="conditional")
@pytest.mark.parametrize("x", generate())
def test_dynamic(x): pass
""")
    (tmp_path / "app_test.py").write_text("def test_suffix(): pass\n")
    (tmp_path / "helpers.py").write_text("def test_helper(): pass\n")
    codebase = Codebase(tmp_path)
    project = python(codebase)
    assert [(t.function.name, t.is_ignored, t.is_parameterized, t.case_count) for t in project.tests] == [
        ("test_suffix", False, False, 1),
        ("test_first", False, False, 1),
        ("test_send", True, True, 6),
        ("test_case", True, False, 1),
        ("test_dynamic", False, True, None),
    ]
    assert project.tests_in(project.files[1]) == ()
    assert project.tests_in(tuple(files(codebase))[2]) == project.tests[1:]
    method = project.tests[2]
    assert method.function is project.methods_of(project.classes[0])[0]
    assert method.place == method.function.place


def test_discovery_reuses_decorator_syntax_and_looks_up_this_revisions_test(tmp_path: Path) -> None:
    path = tmp_path / "test_app.py"
    path.write_text("class TestApp:\n    def test_run(self): pass\n")
    before = python(Codebase(tmp_path)).functions[0]
    path.write_text("""\
@pytest.mark.parametrize("x", [1,  2])
class TestApp:
    @(pytest.mark.skip)
    def test_run(self, x): pass
    def test_other(self, x): pass
    def helper(self): pass
""")
    head = python(Codebase(tmp_path))
    current, other, helper = head.functions
    with patch("ast.parse", side_effect=AssertionError), patch("ast.unparse", side_effect=AssertionError):
        test = head.test_of(before)
        assert test is not None
        assert test is head.tests[0] and test.function is current
        assert test.is_ignored and test.case_count == 2
        assert head.test_of(other) is head.tests[1]
        assert head.tests[1].case_count == 2
        assert head.test_of(helper) is None
        assert current.decorators == ("(pytest.mark.skip)",)
        (marker,) = head.classes[0].decorator_expressions
        assert isinstance(marker, py.Call)
        assert head.files[0].text_of(marker.span) == 'pytest.mark.parametrize("x", [1,  2])'
