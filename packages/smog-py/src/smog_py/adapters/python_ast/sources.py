"""Written Python source and the locations and text corresponding to AST nodes."""

import ast
import keyword
import tokenize
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass
from io import StringIO
from itertools import accumulate
from token import tok_name

from smog.domain.paths import CodebasePath
from smog_py.domain.comments import Comment
from smog_py.domain.places import Place, Span, Token, TokenKind
from smog_py.domain.python import File

type Located = (
    ast.stmt | ast.expr | ast.excepthandler | ast.arg | ast.keyword | ast.alias | ast.pattern | ast.type_param
)


@dataclass(frozen=True)
class Header:
    start: Place
    name: Place
    decorators: tuple[str, ...]
    tokens: tuple[tokenize.TokenInfo, ...]

    def index(self, place: Place) -> int:
        return bisect_left(self.tokens, (place.line, place.column - 1), key=lambda token: token.start)


class Source:
    def __init__(self, file: CodebasePath, source: str):
        self.path = file
        self._character_starts: dict[int, tuple[int, ...]] = {}
        # Normalize physical lines for tokenize, retaining the original endings for source slices.
        tokens = list(tokenize.generate_tokens(StringIO(source, newline=None).readline))
        self.file = self._source_file(source, tokens)
        self.headers = self._headers(iter(tokens))

    def _source_file(self, text: str, written: list[tokenize.TokenInfo]) -> File:
        tokens: list[Token] = []
        comments: list[Comment] = []
        for index, token in enumerate(written):
            if token.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE, tokenize.NL, tokenize.ENDMARKER):
                continue
            if token.start == token.end:
                continue
            end = token.end
            # tokenize can omit the second brace of a doubled literal brace from the range.
            if (
                tok_name[token.type] in ("FSTRING_MIDDLE", "TSTRING_MIDDLE")
                and token.string.endswith(("{", "}"))
                and written[index + 1].start == (end[0], end[1] + 1)
            ):
                end = written[index + 1].start
            span = Span(self._token_place(token.start), self._token_place(end))
            if token.type == tokenize.COMMENT:
                comments.append(Comment(span=span, text=token.string))
                continue
            if token.type == tokenize.NAME:
                kind = TokenKind.KEYWORD if keyword.iskeyword(token.string) else TokenKind.IDENTIFIER
            elif token.type in (tokenize.NUMBER, tokenize.STRING) or tok_name[token.type].startswith(
                ("FSTRING_", "TSTRING_")
            ):
                kind = TokenKind.LITERAL
            else:
                kind = TokenKind.PUNCTUATION
            tokens.append(Token(kind, span))
        return File(path=self.path, text=text, tokens=tuple(tokens), comments=tuple(comments))

    def _headers(self, tokens: Iterator[tokenize.TokenInfo]) -> dict[int, Header]:
        """Tokens locate names and decorator markers, including on continued physical lines."""
        headers: dict[int, Header] = {}
        decorators: list[str] = []
        start: Place | None = None
        for first in tokens:
            if first.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER):
                continue
            # Consume a logical line so an infix @ can never start a decorator.
            line = [first]
            for token in tokens:
                if token.type == tokenize.NEWLINE:
                    break
                if token.type not in (tokenize.COMMENT, tokenize.NL):
                    line.append(token)
            row, column = first.start
            if first.string == "@":
                start = start or Place(self.path, row, column + 1)
                decorators.append(
                    self.file.text_of(Span(self._token_place(line[1].start), self._token_place(line[-1].end)))
                )
            elif first.string in ("class", "def") or (first.string == "async" and line[1].string == "def"):
                name = line[2] if first.string == "async" else line[1]
                headers[row] = Header(
                    start or Place(self.path, row, column + 1),
                    Place(self.path, name.start[0], name.start[1] + 1),
                    tuple(decorators),
                    tuple(line),
                )
                decorators.clear()
                start = None
        return headers

    def _token_place(self, position: tuple[int, int]) -> Place:
        return Place(self.path, position[0], position[1] + 1)

    def _place(self, line: int, byte_offset: int) -> Place:
        starts = self._character_starts.get(line)
        if starts is None:
            # The UTF-8 offset of each character, computed once per line. Empty for ASCII, where offsets are columns.
            text = self.file.line_texts[line - 1]
            starts = () if text.isascii() else tuple(accumulate((len(c.encode()) for c in text), initial=0))
            self._character_starts[line] = starts
        return Place(self.path, line, (bisect_left(starts, byte_offset) if starts else byte_offset) + 1)

    def span(self, node: Located) -> Span:
        """Convert a node parsed from this file from UTF-8 byte offsets to character columns."""
        assert node.end_lineno is not None and node.end_col_offset is not None
        return Span(self._place(node.lineno, node.col_offset), self._place(node.end_lineno, node.end_col_offset))

    def expression_span(self, node: ast.expr, header: Header) -> Span:
        span = self.span(node)
        start, end = span.start, span.end
        left, right = header.index(start), header.index(end)
        tokens = header.tokens
        # AST ranges omit grouping parentheses. Stop at the class argument list itself.
        while left >= 2 and right < len(tokens) and tokens[left - 1].string == "(" and tokens[right].string == ")":
            if tokens[left - 2].type == tokenize.NAME or tokens[left - 2].string == "]":
                break
            left -= 1
            start = self._token_place(tokens[left].start)
            end = self._token_place(tokens[right].end)
            right += 1
        return Span(start, end)

    def expression(self, node: ast.expr, header: Header) -> str:
        return self.file.text_of(self.expression_span(node, header))

    def statement_span(self, node: ast.stmt, header: Header | None = None) -> Span:
        """Include any decorators attached to a declaration."""
        span = self.span(node)
        return Span(header.start, span.end) if header else span

    def body_span(self, node: ast.FunctionDef | ast.AsyncFunctionDef, *, has_docstring: bool) -> Span:
        """Start at the first statement after the docstring, including any nested decorators."""
        end = self.span(node).end
        if has_docstring and len(node.body) == 1:
            return Span(end, end)
        first = node.body[1 if has_docstring else 0]
        header = (
            self.headers[first.lineno]
            if isinstance(first, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            else None
        )
        return Span(self.statement_span(first, header).start, end)

    def parameter_span(self, arg: ast.arg, header: Header, default: Span | None, *, variadic: bool) -> Span:
        """Include the leading * or ** and the default expression when present."""
        span = self.span(arg)
        start = span.start
        if variadic:
            start = self._token_place(header.tokens[header.index(start) - 1].start)
        return Span(start, default.end if default else span.end)
