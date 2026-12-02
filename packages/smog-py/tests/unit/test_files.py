import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_py.domain.places import Place, Span, Token, TokenKind
from smog_py.domain.python import File, Function, Module, Python

PATH = CodebasePath("src/app.py")


def span(line: int, column: int, end_line: int, end_column: int) -> Span:
    return Span(Place(PATH, line, column), Place(PATH, end_line, end_column))


def test_inspect_decorated_function_and_tokens_by_character_position() -> None:
    declaration = '@trace(\n    "🌍",\n)\ndef café():\n    return "é"'
    function = Function(name="café", within=PATH, span=span(2, 1, 6, 15), place=Place(PATH, 5, 5))
    file = File(
        path=PATH,
        text="# example\n" + declaration + "\n",
        tokens=(
            Token(TokenKind.PUNCTUATION, span(2, 1, 2, 2)),
            Token(TokenKind.LITERAL, span(3, 5, 3, 8)),
            Token(TokenKind.KEYWORD, span(5, 1, 5, 4)),
            Token(TokenKind.IDENTIFIER, span(5, 5, 5, 9)),
            Token(TokenKind.LITERAL, span(6, 12, 6, 15)),
        ),
    )
    project = Python(modules=(Module(PATH, items=(function,)),), files=(file,))
    assert project.file(function.span.file) is file
    assert project.lines_of(function) is None
    assert file.text_of(function.span) == declaration
    assert tuple(file.tokens_in(function.span)) == file.tokens
    assert [file.text_of(t.span) for t in file.tokens_in(span(3, 5, 5, 8))] == ['"🌍"', "def"]
    assert file.text_of(span(5, 5, 5, 9)) == "café"


def test_physical_line_endings_and_end_of_file() -> None:
    file = File(path=PATH, text="a\r\nb\fc\r\n\rd\n")
    assert file.line_texts == ("a", "b\fc", "", "d")
    assert file.text_of(span(1, 2, 5, 1)) == "\r\nb\fc\r\n\rd\n"
    assert file.text_of(span(5, 1, 5, 1)) == ""
    empty = File(path=PATH, text="")
    assert empty.line_texts == ()
    assert empty.text_of(span(1, 1, 1, 1)) == ""


def test_rejects_invalid_source_queries_and_duplicate_files() -> None:
    file = File(path=PATH, text="abc")
    other = Place(CodebasePath("other.py"), 1)
    for invalid in (Span(other, other), span(1, 1, 2, 1), span(1, 1, 1, 5)):
        with pytest.raises(DomainError):
            file.text_of(invalid)
        with pytest.raises(DomainError):
            file.tokens_in(invalid)
        with pytest.raises(DomainError):
            file.code_lines(invalid)
    with pytest.raises(DomainError):
        Python(modules=(), files=(file,)).file(other.file)
    with pytest.raises(DomainError):
        Python(modules=(), files=(file, file))


def test_rejects_overlapping_and_empty_tokens() -> None:
    first = Token(TokenKind.IDENTIFIER, span(1, 1, 1, 3))
    for invalid in (span(1, 2, 1, 4), span(1, 3, 1, 3)):
        with pytest.raises(DomainError):
            File(path=PATH, text="abc", tokens=(first, Token(TokenKind.IDENTIFIER, invalid)))


def test_code_lines_clip_partially_overlapping_tokens_to_the_span() -> None:
    file = File(
        path=PATH,
        text='"""é\n\nend"""  # comment\n',
        tokens=(Token(TokenKind.LITERAL, span(1, 1, 3, 7)),),
    )
    assert file.code_lines() == {1, 2, 3}
    assert file.code_lines(span(1, 4, 3, 1)) == {1, 2}
    assert file.code_lines(span(2, 1, 3, 2)) == {2, 3}
    assert file.code_lines(span(3, 2, 3, 2)) == set()
    assert file.code_lines(span(3, 7, 4, 1)) == set()
    middle = span(2, 1, 3, 1)
    assert file.code_lines(middle, excluding=(middle,)) == {2}
    assert file.code_lines(middle, excluding=(file.tokens[0].span,)) == set()


def test_exclusions_remove_only_fully_contained_tokens() -> None:
    first = Token(TokenKind.KEYWORD, span(1, 1, 1, 7))
    second = Token(TokenKind.IDENTIFIER, span(1, 8, 1, 13))
    file = File(path=PATH, text="return value", tokens=(first, second))
    assert file.code_lines(excluding=(first.span,)) == {1}
    assert file.code_lines(excluding=(first.span, span(1, 8, 1, 12))) == {1}
    assert file.code_lines(excluding=(first.span, second.span)) == set()
