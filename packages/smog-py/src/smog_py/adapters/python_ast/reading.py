"""Build declarations and imports from an AST and its written source."""

import ast
from collections.abc import Iterator
from dataclasses import replace
from typing import cast

from smog.domain.paths import CodebasePath
from smog_py.adapters.python_ast.sources import Header, Source
from smog_py.adapters.python_ast.syntax import Syntax
from smog_py.domain import syntax
from smog_py.domain.functions import FunctionBody, Parameter, ParameterKind
from smog_py.domain.python import Class, ClassKeyword, Function, Import, ImportedName, Module
from smog_py.domain.types import TypeParameter, TypeParameterKind

type Definition = ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef


def _statements(body: list[ast.stmt]) -> Iterator[Definition | ast.Import | ast.ImportFrom]:
    """Find declarations and imports in written order, stopping at nested scopes."""
    pending: list[ast.AST] = list(reversed(body))
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom)):
            yield node
        elif isinstance(node, (ast.stmt, ast.ExceptHandler, ast.match_case)):
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


class Reading:
    def __init__(self, source: Source):
        self.source = source
        self.syntax = Syntax(source)

    def module(self, tree: ast.Module, root: CodebasePath) -> Module:
        imports: list[Import] = []
        items = self._scope(tree.body, self.source.path, imports)
        return Module(self.source.path, root, tuple(imports), items)

    def _scope(
        self, body: list[ast.stmt], within: CodebasePath | str, imports: list[Import]
    ) -> tuple[Function | Class, ...]:
        items: list[Function | Class] = []
        occurrences: dict[str, int] = {}
        for node in _statements(body):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                span = self.source.statement_span(node)
                names = tuple(ImportedName(alias.name, alias.asname) for alias in node.names)
                from_module = "." * node.level + (node.module or "") if isinstance(node, ast.ImportFrom) else None
                imports.append(Import(span, names, from_module))
                continue

            occurrences[node.name] = occurrences.get(node.name, 0) + 1
            header = self.source.headers[node.lineno]
            target = Class if isinstance(node, ast.ClassDef) else Function
            documentation = ast.get_docstring(node)
            declaration = target(
                name=node.name,
                within=within,
                occurrence=occurrences[node.name],
                span=self.source.statement_span(node, header),
                place=header.name,
                decorators=header.decorators,
                _parsed_decorators=tuple(
                    (text, cast(syntax.Expr, self.syntax.convert(expression)))
                    for text, expression in zip(header.decorators, node.decorator_list, strict=True)
                ),
                documentation=documentation or "",
                type_parameters=tuple(self._type_parameter(param, header) for param in node.type_params),
            )
            nested = self._scope(node.body, declaration.path, imports)
            if isinstance(node, ast.ClassDef):
                assert isinstance(declaration, Class)
                declaration = replace(
                    declaration,
                    items=nested,
                    bases=tuple(self.source.expression(base, header) for base in node.bases),
                    keywords=tuple(
                        ClassKeyword(kw.arg, self.source.expression(kw.value, header)) for kw in node.keywords
                    ),
                )
            else:
                assert isinstance(declaration, Function)
                declaration = replace(
                    declaration,
                    items=nested,
                    is_async=isinstance(node, ast.AsyncFunctionDef),
                    body=FunctionBody(
                        self.source.body_span(node, has_docstring=documentation is not None),
                        tuple(cast(syntax.Stmt, self.syntax.convert(statement)) for statement in node.body),
                    ),
                    parameters=tuple(self._parameters(node.args, header)),
                    returns=self.source.expression(node.returns, header) if node.returns is not None else None,
                )
            items.append(declaration)
        return tuple(items)

    def _parameters(self, args: ast.arguments, header: Header) -> Iterator[Parameter]:
        def parameter(arg: ast.arg, kind: ParameterKind, default: ast.expr | None = None) -> Parameter:
            variadic = kind in (ParameterKind.VAR_POSITIONAL, ParameterKind.VAR_KEYWORD)
            value = self.source.expression_span(default, header) if default is not None else None
            return Parameter(
                span=self.source.parameter_span(arg, header, value, variadic=variadic),
                name=arg.arg,
                kind=kind,
                annotation=self.source.expression(arg.annotation, header) if arg.annotation is not None else None,
                default=self.source.file.text_of(value) if value else None,
            )

        positional = args.posonlyargs + args.args
        # Defaults align with the last positional parameters, across the slash.
        required = len(positional) - len(args.defaults)
        for index, arg in enumerate(positional):
            kind = (
                ParameterKind.POSITIONAL_ONLY if index < len(args.posonlyargs) else ParameterKind.POSITIONAL_OR_KEYWORD
            )
            yield parameter(arg, kind, args.defaults[index - required] if index >= required else None)
        if args.vararg:
            yield parameter(args.vararg, ParameterKind.VAR_POSITIONAL)
        for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True):
            yield parameter(arg, ParameterKind.KEYWORD_ONLY, default)
        if args.kwarg:
            yield parameter(args.kwarg, ParameterKind.VAR_KEYWORD)

    def _type_parameter(self, node: ast.type_param, header: Header) -> TypeParameter:
        bound = None
        if isinstance(node, ast.TypeVar):
            kind = TypeParameterKind.TYPE_VAR
            if node.bound is not None:
                bound = self.source.expression(node.bound, header)
        elif isinstance(node, ast.TypeVarTuple):
            kind = TypeParameterKind.TYPE_VAR_TUPLE
        else:
            assert isinstance(node, ast.ParamSpec)
            kind = TypeParameterKind.PARAM_SPEC
        return TypeParameter(
            name=node.name,
            kind=kind,
            bound=bound,
            default=self.source.expression(node.default_value, header) if node.default_value is not None else None,
        )
