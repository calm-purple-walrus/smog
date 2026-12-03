"""Translate one elaborated module, preserving source and declaration order."""

from dataclasses import replace
from typing import TypedDict

from smog_lean.adapters.frontend.expressions import expression
from smog_lean.adapters.frontend.json_values import array, boolean, natural, obj, string
from smog_lean.adapters.frontend.syntax import code_tokens, written_node
from smog_lean.domain import lean
from smog_lean.domain.comments import Comment, CommentKind
from smog_lean.domain.expressions import BinderKind, Expr
from smog_lean.domain.lints import LintScope, LintSetting
from smog_lean.domain.places import Place, Span
from smog_lean.domain.syntax import SyntaxForm, SyntaxNode


class _Common(TypedDict):
    module: str
    within: str
    name: str
    span: Span
    name_span: Span | None
    type_span: Span | None
    body_span: Span | None
    written_type: SyntaxNode | None
    written_body: SyntaxNode | None
    attributes: tuple[lean.Attribute, ...]
    binders: tuple[lean.Binder, ...]
    documentation: str
    is_protected: bool
    visibility: lean.Visibility
    elaborated_type: Expr
    elaborated_body: Expr | None


class Reading:
    def __init__(self, module: str, file: lean.File):
        self.module = module
        self.file = file
        self._nodes: list[SyntaxNode] = []

    def span(self, value: object) -> Span:
        first, last = array(value)

        def place(pair: object) -> Place:
            line, column = array(pair)
            return Place(self.file.path, natural(line), natural(column))

        span = Span(place(first), place(last))
        self.file.text_of(span)
        return span

    def optional_span(self, value: object) -> Span | None:
        return None if value is None else self.span(value)

    def _node(self, value: object) -> SyntaxNode:
        index = natural(value)
        if index >= len(self._nodes):
            raise ValueError(f"unknown syntax node {index} in {self.module}")
        return self._nodes[index]

    def _read_node(self, value: object) -> SyntaxNode:
        fields = obj(value)
        form = SyntaxForm(string(fields["form"]))
        span = self.optional_span(fields["span"])
        token = fields["token"]
        spelling = None if token is None else string(token)
        if spelling is not None and span is not None:
            spelling = self.file.text_of(span)
        return written_node(
            kind=string(fields["kind"]),
            form=form,
            span=span,
            token=spelling,
            children=tuple(map(self._node, array(fields["children"]))),
        )

    def common(self, fields: dict[str, object]) -> _Common:
        attrs = map(obj, array(fields["attributes"]))
        binders = map(obj, array(fields["binders"]))
        written_type = self._node(fields["writtenType"]) if fields["writtenType"] is not None else None
        written_body = self._node(fields["writtenBody"]) if fields["writtenBody"] is not None else None
        return _Common(
            module=self.module,
            within=string(fields["within"]),
            name=string(fields["name"]),
            span=self.span(fields["span"]),
            name_span=self.optional_span(fields["nameSpan"]),
            written_type=written_type,
            written_body=written_body,
            type_span=written_type.span if written_type else None,
            body_span=written_body.span if written_body else None,
            attributes=tuple(lean.Attribute(name=string(a["name"]), span=self.span(a["span"])) for a in attrs),
            binders=tuple(
                lean.Binder(
                    names=tuple(map(string, array(b["names"]))), kind=BinderKind(b["kind"]), span=self.span(b["span"])
                )
                for b in binders
            ),
            # Lean 4.35 includes the spaces and newlines before the closing -/ in getDocString.
            documentation=string(fields["doc"]).rstrip(" \n"),
            is_protected=boolean(fields["protected"]),
            visibility=lean.Visibility(fields["visibility"]),
            elaborated_type=expression(fields["type"]),
            elaborated_body=expression(fields["body"]) if fields["body"] is not None else None,
        )

    def item(self, value: object) -> lean.Item:
        fields = obj(value)
        common = self.common(fields)
        members = tuple(map(obj, array(fields["members"])))
        match string(fields["kind"]):
            case ("def" | "abbrev" | "opaque") as kind:
                return lean.Definition(**common, keyword=kind)
            case "theorem":
                return lean.Theorem(**common)
            case "axiom":
                return lean.Axiom(**common)
            case "instance":
                return lean.Instance(**common)
            case "inductive":
                if any(c["kind"] != "constructor" for c in members):
                    raise ValueError("unexpected inductive member")
                return lean.Inductive(
                    **common,
                    constructors=tuple(
                        lean.Constructor(**self.common(c), field_count=natural(c["fieldCount"])) for c in members
                    ),
                    parameter_count=natural(fields["parameters"]),
                    index_count=natural(fields["indices"]),
                    is_recursive=boolean(fields["recursive"]),
                )
            case ("class" | "structure") as kind:
                if any(f["kind"] != "field" for f in members):
                    raise ValueError("unexpected structure member")
                return (lean.Class if kind == "class" else lean.Structure)(
                    **common, fields=tuple(lean.Field(**self.common(f)) for f in members)
                )
            case other:
                raise ValueError(f"unknown Lean declaration {other}")

    def _comment(self, value: object) -> Comment:
        fields = obj(value)
        span = self.span(fields["span"])
        return Comment(kind=CommentKind(string(fields["kind"])), span=span, text=self.file.text_of(span))

    def _import(self, value: object) -> lean.Import:
        fields = obj(value)
        return lean.Import(
            module=string(fields["module"]),
            span=self.span(fields["span"]),
            is_public=boolean(fields["public"]),
            is_meta=boolean(fields["meta"]),
            import_all=boolean(fields["all"]),
        )

    def _reference(self, value: object) -> lean.Reference:
        fields = obj(value)
        return lean.Reference(
            span=self.span(fields["span"]), target=string(fields["target"]), module=string(fields["module"])
        )

    def _test(self, value: object) -> lean.Test:
        fields = obj(value)
        return lean.Test(
            module=self.module,
            kind=lean.TestKind(string(fields["kind"])),
            place=self.span(fields["keywordSpan"]).start,
            span=self.span(fields["span"]),
        )

    def _lint_setting(self, value: object) -> LintSetting:
        fields = obj(value)
        return LintSetting(
            option=string(fields["option"]),
            value=boolean(fields["value"]),
            span=self.span(fields["span"]),
            scope=self.span(fields["scope"]),
            scope_kind=LintScope(string(fields["scopeKind"])),
        )

    def read(self, value: object) -> tuple[lean.Module, lean.File]:
        record = obj(value)
        if natural(record["schema"]) != 7 or record["module"] != self.module:
            raise ValueError(f"unexpected frontend schema or module for {self.module}")
        self._nodes.clear()
        for node in array(record["syntax"]):
            self._nodes.append(self._read_node(node))
        header = self._node(record["header"])
        commands = tuple(map(self._node, array(record["commands"])))
        module = lean.Module(
            name=self.module,
            file=self.file.path,
            header=header,
            imports=tuple(map(self._import, array(record["imports"]))),
            references=tuple(map(self._reference, array(record["references"]))),
            tests=tuple(map(self._test, array(record["tests"]))),
            lint_settings=tuple(map(self._lint_setting, array(record["lintSettings"]))),
            commands=commands,
            items=tuple(map(self.item, array(record["items"]))),
        )
        return module, replace(
            self.file,
            token_spans=code_tokens((header, *commands)),
            comments=tuple(map(self._comment, array(record["comments"]))),
        )
