"""Read statements, expressions and patterns from rust-analyzer's active syntax tree."""

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import TypedDict

import rust_analyzer as ra

from smog_rs.adapters.rust_analyzer.loading import RustAnalyzerError
from smog_rs.domain import expressions as e
from smog_rs.domain.attributes import Attribute
from smog_rs.domain.places import Place, Span
from smog_rs.domain.types import Type


@dataclass(kw_only=True)
class BodyReader:
    code: ra.SemanticsImpl
    span: Callable[[ra.SyntaxNode], Span]
    token_span: Callable[[ra.SyntaxNode, ra.SyntaxToken], Span]
    type_of: Callable[[ra.Type], Type]
    field_owner: Callable[[ra.Field], Type]
    resolve_path: Callable[[ra.AstPath], Place | None]
    path_name: Callable[[ra.AstPath], str | None]
    definition_name: Callable[[ra.ModuleDef], str | None]
    function_name: Callable[[ra.Function], str | None]
    attributes: Callable[[ra.SyntaxNode], tuple[Attribute, ...]]
    active: Callable[[ra.SyntaxNode], bool]
    under_attribute: bool = False

    def block(self, node: ra.AstBlockExpr) -> e.BlockExpression:
        return _Tree(self).read_one(node.syntax(), e.BlockExpression)

    def expression(self, node: ra.AstExpr) -> e.Expression:
        return _Tree(self).read_one(node.syntax(), e.Expression)

    def pattern(self, node: ra.AstPat) -> e.Pattern:
        return _Tree(self).read_one(node.syntax(), e.Pattern)


class _PatternInfo(TypedDict):
    span: Span
    type: Type | None


class _ExpressionInfo(_PatternInfo):
    attributes: tuple[Attribute, ...]


def _required[T](value: T | None) -> T:
    if value is None:
        raise _Unreadable("rust-analyzer returned incomplete body syntax")
    return value


class _Unreadable(RustAnalyzerError):
    pass


def _at[T](values: tuple[T, ...], index: int) -> T:
    try:
        return values[index]
    except IndexError as error:
        raise _Unreadable("rust-analyzer returned incomplete body syntax") from error


def _child(node: ra.SyntaxNode, kind: str) -> ra.SyntaxNode | None:
    return next((child for child in node.children() if repr(child.kind()) == kind), None)


def _tokens(node: ra.SyntaxNode) -> tuple[ra.SyntaxToken, ...]:
    return tuple(
        token
        for element in node.children_with_tokens()
        if (token := element.as_Token()) is not None and not token.kind().is_trivia()
    )


def _label(node: ra.SyntaxNode) -> str | None:
    label = _child(node, "LABEL")
    lifetime = _child(label or node, "LIFETIME")
    return str(lifetime.text()) if lifetime is not None else None


_ITEMS = {
    "FN": e.ItemKind.FUNCTION,
    "STRUCT": e.ItemKind.STRUCT,
    "ENUM": e.ItemKind.ENUM,
    "UNION": e.ItemKind.UNION,
    "TRAIT": e.ItemKind.TRAIT,
    "IMPL": e.ItemKind.IMPLEMENTATION,
    "USE": e.ItemKind.USE,
    "EXTERN_CRATE": e.ItemKind.EXTERN_CRATE,
    "MODULE": e.ItemKind.MODULE,
    "CONST": e.ItemKind.CONSTANT,
    "STATIC": e.ItemKind.STATIC,
    "TYPE_ALIAS": e.ItemKind.TYPE_ALIAS,
    "MACRO_RULES": e.ItemKind.MACRO_RULES,
    "EXTERN_BLOCK": e.ItemKind.EXTERN_BLOCK,
}

# These syntax nodes group body nodes without being a statement, expression or pattern themselves.
_GROUPS = {
    "STMT_LIST",
    "MACRO_STMTS",
    "MACRO_ITEMS",
    "ARG_LIST",
    "FORMAT_ARGS_ARG",
    "LET_ELSE",
    "PARAM_LIST",
    "PARAM",
    "MATCH_ARM_LIST",
    "MATCH_GUARD",
    "RECORD_EXPR_FIELD_LIST",
    "RECORD_PAT_FIELD_LIST",
}
_FIELDS_AND_ARMS = {"RECORD_EXPR_FIELD", "RECORD_PAT_FIELD", "MATCH_ARM"}
_LEAVES = {"LITERAL_PAT", "PATH_PAT", "PATH_EXPR", "MACRO_EXPR", "MACRO_PAT", "MACRO_CALL"}


class _Tree:
    def __init__(self, reader: BodyReader) -> None:
        self.reader = reader
        self.nodes: dict[ra.SyntaxNode, tuple[e.Node, ...]] = {}

    def read_one[T: e.Node](self, root: ra.SyntaxNode, expected: type[T]) -> T:
        nodes = self.read(root)
        if len(nodes) == 1 and isinstance(nodes[0], expected):
            return nodes[0]
        raise _Unreadable(f"{self.reader.span(root)}: expected a Rust {expected.__name__}")

    def read(self, root: ra.SyntaxNode) -> tuple[e.Node, ...]:
        # Fold the tree from its leaves: a chain of binary operators can exceed Python's recursion limit.
        pending = [(root, False)]
        while pending:
            node, visited = pending.pop()
            kind = repr(node.kind())
            if visited:
                self.nodes[node] = self._read_node(node, kind)
                continue
            if not self.reader.active(node):
                continue
            pending.append((node, True))
            if kind not in _LEAVES and not ra.AstItem.can_cast(node.kind()):
                pending.extend((child, False) for child in reversed(list(node.children())) if _in_body(child))
        return self.nodes.get(root, ())

    def _children[T: e.Node](self, node: ra.SyntaxNode, cls: type[T]) -> tuple[T, ...]:
        return tuple(
            value for child in node.children() for value in self.nodes.get(child, ()) if isinstance(value, cls)
        )

    def _of[T: e.Node](self, node: ra.SyntaxNode | None, cls: type[T]) -> T | None:
        if node is not None:
            for found in self.nodes.get(node, ()):
                if isinstance(found, cls):
                    return found
        return None

    def _expr(self, value: ra.AstExpr | ra.AstBlockExpr | None) -> e.Expression | None:
        return None if value is None else self._of(value.syntax(), e.Expression)

    def _pat(self, value: ra.AstPat | None) -> e.Pattern | None:
        return None if value is None else self._of(value.syntax(), e.Pattern)

    def _patterns(self, patterns: Iterable[ra.AstPat]) -> tuple[e.Pattern, ...]:
        return tuple(value for pat in patterns if (value := self._pat(pat)) is not None)

    def _semantic[T: (ra.AstExpr, ra.AstPat, ra.AstPath, ra.AstMacroCall)](self, node: T) -> T:
        """Use the matching node from the compiled attribute expansion for semantic queries."""
        if self.reader.under_attribute:
            candidates = self.reader.code.descend_node_into_attributes(node)
            if len(candidates) == 1:
                return candidates[0]
        return node

    def _inferred(self, info: ra.TypeInfo | None) -> Type | None:
        if info is None or info.original.is_unknown():
            return None
        return self.reader.type_of(info.original)

    def _entries(self, node: ra.SyntaxNode) -> tuple[e.Node, ...]:
        found: list[e.Node] = []
        for element in node.children_with_tokens():
            if (child := element.into_node()) is not None:
                found.extend(self.nodes.get(child, ()))
            elif (token := element.as_Token()) is not None and token.text() == ";":
                found.append(e.EmptyStatement(span=self.reader.token_span(node, token)))
        return tuple(found)

    def _read_node(self, node: ra.SyntaxNode, kind: str) -> tuple[e.Node, ...]:
        if kind in {"STMT_LIST", "MACRO_STMTS"}:
            return self._entries(node)
        if kind in _GROUPS:
            return self._children(node, e.Node)
        if kind == "ERROR":
            raise _Unreadable(f"{self.reader.span(node)}: rust-analyzer could not parse the macro expansion")
        span = self.reader.span(node)
        if (expr := ra.AstExpr.cast(node)) is not None:
            info = self.reader.code.type_of_expr(self._semantic(expr))
            common = _ExpressionInfo(
                span=span,
                attributes=self.reader.attributes(node),
                type=self._inferred(info),
            )
            return (self._expression(node, expr, kind, common),)
        if (pat := ra.AstPat.cast(node)) is not None:
            info = self.reader.code.type_of_pat(self._semantic(pat))
            pattern = _PatternInfo(span=span, type=self._inferred(info))
            return (self._pattern(node, pat, kind, pattern),)
        if kind == "MATCH_ARM":
            arm = _required(ra.AstMatchArm.cast(node))
            guard = arm.guard()
            return (
                e.MatchArm(
                    span=span,
                    pattern=_required(self._pat(arm.pat())),
                    guard=self._expr(guard.condition()) if guard is not None else None,
                    expression=_required(self._expr(arm.expr())),
                ),
            )
        if kind == "RECORD_EXPR_FIELD":
            field = _required(ra.AstRecordExprField.cast(node))
            return (
                e.StructExpressionField(
                    span=span,
                    name=_required(field.field_name()).as_name().as_str(),
                    value=_at(self._children(node, e.Expression), 0),
                ),
            )
        if kind == "RECORD_PAT_FIELD":
            field = _required(ra.AstRecordPatField.cast(node))
            return (
                e.StructPatternField(
                    span=span,
                    name=_required(field.field_name()).as_name().as_str(),
                    pattern=_at(self._children(node, e.Pattern), 0),
                ),
            )
        attrs = self.reader.attributes(node)
        if kind == "EXPR_STMT":
            expr = _required(ra.AstExprStmt.cast(node)).expr()
            if (child := self._expr(expr)) is None and expr is not None and not self.reader.active(expr.syntax()):
                return ()
            return (e.ExpressionStatement(span=span, attributes=attrs, expression=_required(child)),)
        if kind == "LET_STMT":
            let = _required(ra.AstLetStmt.cast(node))
            otherwise = let.let_else()
            return (
                e.LetStatement(
                    span=span,
                    attributes=attrs,
                    pattern=_required(self._pat(let.pat())),
                    initializer=self._expr(let.initializer()),
                    else_block=self._of(_required(otherwise.block_expr()).syntax(), e.BlockExpression)
                    if otherwise is not None
                    else None,
                ),
            )
        if kind in _ITEMS:
            return (e.ItemStatement(span=span, kind=_ITEMS[kind], attributes=attrs),)
        if kind == "MACRO_CALL":
            path, expansion = self._macro(node)
            return (
                e.ExpressionStatement(
                    span=span,
                    attributes=attrs,
                    expression=e.MacroExpression(span=span, attributes=attrs, path=path, expansion=expansion),
                ),
            )
        raise _Unreadable(f"{span}: the Rust body model cannot represent {kind}")

    def _macro(self, node: ra.SyntaxNode) -> tuple[str, tuple[e.Node, ...] | None]:
        call = _required(ra.AstMacroCall.cast(node))
        path = str(_required(_child(node, "PATH")).text())
        expanded = self.reader.code.expand_macro_call(self._semantic(call))
        if expanded is None:
            return path, None
        try:
            return path, _Tree(
                replace(self.reader, under_attribute=False) if self.reader.under_attribute else self.reader
            ).read(expanded.value)
        except _Unreadable as error:
            # Compiler-built-in macros can expand to rust-analyzer's private builtin syntax.
            logging.getLogger(__name__).debug("Cannot read expansion of %s: %s", path, error)
            return path, None

    def _expression(self, node: ra.SyntaxNode, expr: ra.AstExpr, kind: str, common: _ExpressionInfo) -> e.Expression:
        if kind == "BLOCK_EXPR":
            block = _required(expr.as_BlockExpr())
            modifier = block.modifier()
            flag = None
            if modifier is not None and modifier.as_Label() is None:
                if modifier.as_Unsafe() is not None:
                    flag = e.BlockModifier.UNSAFE
                elif modifier.as_Async() is not None:
                    flag = e.BlockModifier.ASYNC
                elif modifier.as_Const() is not None:
                    flag = e.BlockModifier.CONST
                elif modifier.as_Try() is not None:
                    flag = e.BlockModifier.TRY
                else:
                    raise _Unreadable(f"{common['span']}: the Rust body model cannot represent a generator block")
            return e.BlockExpression(
                **common,
                statements=self._children(node, e.Statement),
                final_expression=self._expr(_required(block.stmt_list()).tail_expr()),
                modifier=flag,
                label=_label(node),
            )
        if kind == "LITERAL":
            return e.LiteralExpression(**common, text=_at(_tokens(node), -1).text())
        if kind == "FORMAT_ARGS_EXPR":
            template = next((value for child in node.children() if (value := ra.AstExpr.cast(child))), None)
            arguments: list[tuple[str | None, e.Expression]] = []
            for arg in node.children():
                if repr(arg.kind()) == "FORMAT_ARGS_ARG" and self.reader.active(arg):
                    name = _child(arg, "NAME")
                    arguments.append(
                        (str(name.text()) if name is not None else None, _required(self._of(arg, e.Expression)))
                    )
            return e.FormatArgumentsExpression(
                **common, template=_required(self._expr(template)), arguments=tuple(arguments)
            )
        if kind == "PATH_EXPR":
            path = _required(_required(expr.as_PathExpr()).path())
            semantic_path = self._semantic(path)
            return e.PathExpression(
                **common,
                path=str(path.syntax().text()),
                refers_to=self.reader.path_name(semantic_path) or self.reader.resolve_path(semantic_path),
            )
        if kind == "MACRO_EXPR":
            path, expansion = self._macro(_required(_child(node, "MACRO_CALL")))
            return e.MacroExpression(**common, path=path, expansion=expansion)
        if kind == "UNDERSCORE_EXPR":
            return e.UnderscoreExpression(**common)
        children = self._children(node, e.Expression)
        if kind == "BIN_EXPR":
            binary = _required(ra.AstBinExpr.cast(node))
            op = str(_required(binary.op_kind()))
            left, right = _required(self._expr(binary.lhs())), _required(self._expr(binary.rhs()))
            if op == "=":
                return e.AssignmentExpression(**common, left=left, right=right)
            if op in {"==", "!=", "<", "<=", ">", ">="}:
                return e.ComparisonExpression(**common, left=left, right=right, operator=op)
            if op in {"||", "&&"}:
                return e.LazyBooleanExpression(**common, left=left, right=right, operator=op)
            if op.endswith("="):
                return e.CompoundAssignmentExpression(**common, left=left, right=right, operator=op)
            return e.ArithmeticOrLogicalExpression(**common, left=left, right=right, operator=op)
        if kind == "PREFIX_EXPR":
            operator = _at(_tokens(node), 0).text()
            if operator == "*":
                return e.DereferenceExpression(**common, operand=_at(children, 0))
            return e.NegationExpression(**common, operator=operator, operand=_at(children, 0))
        if kind == "REF_EXPR":
            return e.BorrowExpression(
                **common, operand=_at(children, 0), is_mutable=any(t.text() == "mut" for t in _tokens(node))
            )
        if kind == "CAST_EXPR":
            return e.TypeCastExpression(**common, operand=_at(children, 0))
        if kind == "AWAIT_EXPR":
            return e.AwaitExpression(**common, operand=_at(children, 0))
        if kind == "TRY_EXPR":
            return e.ErrorPropagationExpression(**common, operand=_at(children, 0))
        if kind == "PAREN_EXPR":
            return e.GroupedExpression(**common, expression=_at(children, 0))
        if kind == "TUPLE_EXPR":
            return e.TupleExpression(**common, elements=children)
        if kind == "ARRAY_EXPR":
            array = _required(ra.AstArrayExpr.cast(node)).kind()
            if (repeat := array.as_Repeat()) is not None:
                return e.ArrayExpression(
                    **common, elements=(_required(self._expr(repeat[0])),), length=self._expr(repeat[1])
                )
            return e.ArrayExpression(**common, elements=children)
        if kind == "INDEX_EXPR":
            return e.IndexExpression(**common, operand=_at(children, 0), index=_at(children, 1))
        if kind == "RECORD_EXPR":
            path = _required(ra.AstPath.cast(_required(_child(node, "PATH"))))
            return e.StructExpression(
                **common,
                path=str(path.syntax().text()),
                refers_to=self.reader.path_name(self._semantic(path)),
                fields=self._children(node, e.StructExpressionField),
                base=next(iter(children), None),
            )
        if kind == "FIELD_EXPR":
            field = _required(ra.AstFieldExpr.cast(node))
            access = _required(field.field_access())
            semantic_field = ra.AstFieldExpr.cast(self._semantic(expr).syntax())
            resolution = self.reader.code.resolve_field(semantic_field) if semantic_field else None
            declared = resolution.as_Left() if resolution is not None else None
            owner = self.reader.field_owner(declared) if declared is not None else None
            index = access.as_Index()
            name = index.text() if index is not None else _required(access.as_Name()).as_name().as_str()
            # rust-analyzer also represents numeric fields with an integer token inside a NameRef.
            if name.isdecimal():
                return e.TupleIndexingExpression(**common, operand=_at(children, 0), index=int(name), declared_by=owner)
            return e.FieldExpression(**common, operand=_at(children, 0), field=name, declared_by=owner)
        if kind == "CALL_EXPR":
            call = _required(ra.AstCallExpr.cast(node))
            return e.CallExpression(
                **common, function=_required(self._expr(call.expr())), arguments=self._arguments(call.arg_list())
            )
        if kind == "METHOD_CALL_EXPR":
            method = _required(ra.AstMethodCallExpr.cast(node))
            semantic_call = ra.AstMethodCallExpr.cast(self._semantic(expr).syntax())
            target = self.reader.code.resolve_method_call(semantic_call) if semantic_call else None
            return e.MethodCallExpression(
                **common,
                receiver=_required(self._expr(method.receiver())),
                method=str(_required(method.name_ref()).syntax().text()),
                arguments=self._arguments(method.arg_list()),
                refers_to=self.reader.function_name(target) if target is not None else None,
            )
        if kind == "CLOSURE_EXPR":
            closure = _required(ra.AstClosureExpr.cast(node))
            parameters = _required(closure.param_list()).params()
            return e.ClosureExpression(
                **common,
                parameters=self._patterns(pat for param in parameters if (pat := param.pat()) is not None),
                body=_required(self._expr(closure.body())),
            )
        if kind == "RANGE_EXPR":
            bounds = _required(ra.AstRangeExpr.cast(node))
            return e.RangeExpression(
                **common,
                start=self._expr(bounds.start()),
                end=self._expr(bounds.end()),
                is_inclusive=_required(bounds.op_token()).text() == "..=",
            )
        if kind == "CONTINUE_EXPR":
            return e.ContinueExpression(**common, label=_label(node))
        if kind == "BREAK_EXPR":
            return e.BreakExpression(**common, label=_label(node), value=next(iter(children), None))
        if kind == "RETURN_EXPR":
            return e.ReturnExpression(**common, value=self._expr(_required(ra.AstReturnExpr.cast(node)).expr()))
        if kind == "LET_EXPR":
            let = _required(ra.AstLetExpr.cast(node))
            return e.LetExpression(
                **common, pattern=_required(self._pat(let.pat())), scrutinee=_required(self._expr(let.expr()))
            )
        if kind == "LOOP_EXPR":
            body = _required(_required(expr.as_LoopExpr()).loop_body())
            return e.InfiniteLoopExpression(
                **common, label=_label(node), body=_required(self._of(body.syntax(), e.BlockExpression))
            )
        if kind == "WHILE_EXPR":
            loop = _required(expr.as_WhileExpr())
            return e.PredicateLoopExpression(
                **common,
                label=_label(node),
                condition=_required(self._expr(loop.condition())),
                body=_required(self._of(_required(loop.loop_body()).syntax(), e.BlockExpression)),
            )
        if kind == "FOR_EXPR":
            loop = _required(expr.as_ForExpr())
            return e.IteratorLoopExpression(
                **common,
                label=_label(node),
                pattern=_required(self._pat(loop.pat())),
                iterator=_required(self._expr(loop.iterable())),
                body=_required(self._of(_required(loop.loop_body()).syntax(), e.BlockExpression)),
            )
        if kind == "IF_EXPR":
            branch = _required(expr.as_IfExpr())
            otherwise = branch.else_branch()
            alternative = self._expr(ra.AstExpr.cast(otherwise.syntax())) if otherwise is not None else None
            if alternative is not None and not isinstance(alternative, e.BlockExpression | e.IfExpression):
                raise _Unreadable(f"{common['span']}: unexpected else branch")
            return e.IfExpression(
                **common,
                condition=_required(self._expr(branch.condition())),
                consequence=_required(self._of(_required(branch.then_branch()).syntax(), e.BlockExpression)),
                alternative=alternative,
            )
        if kind == "MATCH_EXPR":
            return e.MatchExpression(
                **common,
                scrutinee=_required(self._expr(_required(expr.as_MatchExpr()).expr())),
                arms=self._children(node, e.MatchArm),
            )
        raise _Unreadable(f"{common['span']}: the Rust body model cannot represent {kind}")

    def _arguments(self, arguments: ra.AstArgList | None) -> tuple[e.Expression, ...]:
        return tuple(value for arg in _required(arguments).args() if (value := self._expr(arg)) is not None)

    def _pattern(self, node: ra.SyntaxNode, pat: ra.AstPat, kind: str, common: _PatternInfo) -> e.Pattern:
        if kind == "WILDCARD_PAT":
            return e.WildcardPattern(**common)
        if kind == "REST_PAT":
            return e.RestPattern(**common)
        if kind == "LITERAL_PAT":
            return e.LiteralPattern(**common, text=str(node.text()))
        if kind == "IDENT_PAT":
            name = str(_required(_child(node, "NAME")).text())
            semantic_pat = self._semantic(pat).as_IdentPat()
            resolved = self.reader.code.resolve_bind_pat_to_const(semantic_pat) if semantic_pat else None
            if resolved is not None:
                return e.PathPattern(**common, path=name, refers_to=self.reader.definition_name(resolved))
            tokens = {token.text() for token in _tokens(node)}
            return e.IdentifierPattern(
                **common,
                name=name,
                is_reference="ref" in tokens,
                is_mutable="mut" in tokens,
                subpattern=self._pat(_required(pat.as_IdentPat()).pat()),
            )
        if kind in {"PATH_PAT", "TUPLE_STRUCT_PAT", "RECORD_PAT"}:
            path = _required(ra.AstPath.cast(_required(_child(node, "PATH"))))
            name, refers_to = str(path.syntax().text()), self.reader.path_name(self._semantic(path))
            if kind == "PATH_PAT":
                return e.PathPattern(**common, path=name, refers_to=refers_to)
            if kind == "TUPLE_STRUCT_PAT":
                return e.TupleStructPattern(
                    **common,
                    path=name,
                    refers_to=refers_to,
                    elements=self._patterns(_required(ra.AstTupleStructPat.cast(node)).fields()),
                )
            fields = _required(_required(ra.AstRecordPat.cast(node)).record_pat_field_list())
            return e.StructPattern(
                **common,
                path=name,
                refers_to=refers_to,
                fields=self._children(node, e.StructPatternField),
                has_rest=fields.rest_pat() is not None,
            )
        if kind == "TUPLE_PAT":
            return e.TuplePattern(**common, elements=self._patterns(_required(ra.AstTuplePat.cast(node)).fields()))
        if kind == "PAREN_PAT":
            return e.GroupedPattern(**common, pattern=_required(self._pat(_required(ra.AstParenPat.cast(node)).pat())))
        if kind == "SLICE_PAT":
            return e.SlicePattern(**common, elements=self._patterns(_required(ra.AstSlicePat.cast(node)).pats()))
        if kind == "REF_PAT":
            return e.ReferencePattern(
                **common,
                pattern=_required(self._pat(_required(ra.AstRefPat.cast(node)).pat())),
                is_mutable=any(t.text() == "mut" for t in _tokens(node)),
            )
        if kind == "OR_PAT":
            return e.OrPattern(**common, alternatives=self._patterns(_required(ra.AstOrPat.cast(node)).pats()))
        if kind == "RANGE_PAT":
            bounds = _required(ra.AstRangePat.cast(node))
            start, end = bounds.start(), bounds.end()
            return e.RangePattern(
                **common,
                start=self._pat(start),
                end=self._pat(end),
                is_inclusive=_required(bounds.op_token()).text() in {"..=", "..."},
            )
        if kind == "MACRO_PAT":
            path, expansion = self._macro(_required(_child(node, "MACRO_CALL")))
            return e.MacroPattern(**common, path=path, expansion=expansion)
        raise _Unreadable(f"{common['span']}: the Rust body model cannot represent {kind}")


def _in_body(node: ra.SyntaxNode) -> bool:
    kind = repr(node.kind())
    return (
        kind in _GROUPS
        or kind in _FIELDS_AND_ARMS
        or kind in {"LET_STMT", "EXPR_STMT", "ERROR"}
        or ra.AstItem.can_cast(node.kind())
        or ra.AstExpr.cast(node) is not None
        or ra.AstPat.cast(node) is not None
    )
