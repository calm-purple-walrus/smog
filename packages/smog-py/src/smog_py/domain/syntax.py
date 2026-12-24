"""Python syntax types. Generated from CPython v3.14.0 by scripts/generate_syntax.py."""

from __future__ import annotations

from dataclasses import dataclass

from smog_py.domain._syntax import LiteralValue, SpannedNode, SyntaxNode


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ModuleNode(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Module(ModuleNode):
    body: tuple[Stmt, ...]
    type_ignores: tuple[TypeIgnoreNode, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Interactive(ModuleNode):
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Expression(ModuleNode):
    body: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class FunctionType(ModuleNode):
    argtypes: tuple[Expr, ...]
    returns: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Stmt(SpannedNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class FunctionDef(Stmt):
    name: str
    args: Arguments
    body: tuple[Stmt, ...]
    decorator_list: tuple[Expr, ...]
    returns: Expr | None
    type_comment: str | None
    type_params: tuple[TypeParam, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class AsyncFunctionDef(Stmt):
    name: str
    args: Arguments
    body: tuple[Stmt, ...]
    decorator_list: tuple[Expr, ...]
    returns: Expr | None
    type_comment: str | None
    type_params: tuple[TypeParam, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ClassDef(Stmt):
    name: str
    bases: tuple[Expr, ...]
    keywords: tuple[Keyword, ...]
    body: tuple[Stmt, ...]
    decorator_list: tuple[Expr, ...]
    type_params: tuple[TypeParam, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Return(Stmt):
    value: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Delete(Stmt):
    targets: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Assign(Stmt):
    targets: tuple[Expr, ...]
    value: Expr
    type_comment: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TypeAlias(Stmt):
    name: Expr
    type_params: tuple[TypeParam, ...]
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class AugAssign(Stmt):
    target: Expr
    op: Operator
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class AnnAssign(Stmt):
    target: Expr
    annotation: Expr
    value: Expr | None
    simple: int


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class For(Stmt):
    target: Expr
    iter: Expr
    body: tuple[Stmt, ...]
    orelse: tuple[Stmt, ...]
    type_comment: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class AsyncFor(Stmt):
    target: Expr
    iter: Expr
    body: tuple[Stmt, ...]
    orelse: tuple[Stmt, ...]
    type_comment: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class While(Stmt):
    test: Expr
    body: tuple[Stmt, ...]
    orelse: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class If(Stmt):
    test: Expr
    body: tuple[Stmt, ...]
    orelse: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class With(Stmt):
    items: tuple[WithItem, ...]
    body: tuple[Stmt, ...]
    type_comment: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class AsyncWith(Stmt):
    items: tuple[WithItem, ...]
    body: tuple[Stmt, ...]
    type_comment: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Match(Stmt):
    subject: Expr
    cases: tuple[MatchCase, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Raise(Stmt):
    exc: Expr | None
    cause: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Try(Stmt):
    body: tuple[Stmt, ...]
    handlers: tuple[ExceptionHandler, ...]
    orelse: tuple[Stmt, ...]
    finalbody: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TryStar(Stmt):
    body: tuple[Stmt, ...]
    handlers: tuple[ExceptionHandler, ...]
    orelse: tuple[Stmt, ...]
    finalbody: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Assert(Stmt):
    test: Expr
    msg: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Import(Stmt):
    names: tuple[Alias, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ImportFrom(Stmt):
    module: str | None
    names: tuple[Alias, ...]
    level: int | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Global(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Nonlocal(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ExprStmt(Stmt):
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Pass(Stmt):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Break(Stmt):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Continue(Stmt):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Expr(SpannedNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class BoolOp(Expr):
    op: BooleanOperator
    values: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class NamedExpr(Expr):
    target: Expr
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class BinOp(Expr):
    left: Expr
    op: Operator
    right: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class UnaryOp(Expr):
    op: UnaryOperator
    operand: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Lambda(Expr):
    args: Arguments
    body: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class IfExp(Expr):
    test: Expr
    body: Expr
    orelse: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Dict(Expr):
    keys: tuple[Expr | None, ...]
    values: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Set(Expr):
    elts: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ListComp(Expr):
    elt: Expr
    generators: tuple[Comprehension, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class SetComp(Expr):
    elt: Expr
    generators: tuple[Comprehension, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class DictComp(Expr):
    key: Expr
    value: Expr
    generators: tuple[Comprehension, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class GeneratorExp(Expr):
    elt: Expr
    generators: tuple[Comprehension, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Await(Expr):
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Yield(Expr):
    value: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class YieldFrom(Expr):
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Compare(Expr):
    left: Expr
    ops: tuple[ComparisonOperator, ...]
    comparators: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Call(Expr):
    func: Expr
    args: tuple[Expr, ...]
    keywords: tuple[Keyword, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class FormattedValue(Expr):
    value: Expr
    conversion: int
    format_spec: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Interpolation(Expr):
    value: Expr
    str: str | None
    conversion: int
    format_spec: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class JoinedStr(Expr):
    values: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TemplateStr(Expr):
    values: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Constant(Expr):
    value: LiteralValue
    kind: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Attribute(Expr):
    value: Expr
    attr: str
    ctx: ExprContext


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Subscript(Expr):
    value: Expr
    slice: Expr
    ctx: ExprContext


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Starred(Expr):
    value: Expr
    ctx: ExprContext


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Name(Expr):
    id: str
    ctx: ExprContext


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class List(Expr):
    elts: tuple[Expr, ...]
    ctx: ExprContext


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Tuple(Expr):
    elts: tuple[Expr, ...]
    ctx: ExprContext


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Slice(Expr):
    lower: Expr | None
    upper: Expr | None
    step: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ExprContext(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Load(ExprContext):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Store(ExprContext):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Del(ExprContext):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class BooleanOperator(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class And(BooleanOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Or(BooleanOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Operator(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Add(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Sub(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Mult(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatMult(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Div(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Mod(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Pow(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class LShift(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class RShift(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class BitOr(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class BitXor(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class BitAnd(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class FloorDiv(Operator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class UnaryOperator(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Invert(UnaryOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Not(UnaryOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class UAdd(UnaryOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class USub(UnaryOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ComparisonOperator(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Eq(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class NotEq(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Lt(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class LtE(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Gt(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class GtE(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Is(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class IsNot(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class In(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class NotIn(ComparisonOperator):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Comprehension(SyntaxNode):
    target: Expr
    iter: Expr
    ifs: tuple[Expr, ...]
    is_async: int


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ExceptionHandler(SpannedNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ExceptHandler(ExceptionHandler):
    type: Expr | None
    name: str | None
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Arguments(SyntaxNode):
    posonlyargs: tuple[Arg, ...]
    args: tuple[Arg, ...]
    vararg: Arg | None
    kwonlyargs: tuple[Arg, ...]
    kw_defaults: tuple[Expr | None, ...]
    kwarg: Arg | None
    defaults: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Arg(SpannedNode):
    arg: str
    annotation: Expr | None
    type_comment: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Keyword(SpannedNode):
    arg: str | None
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Alias(SpannedNode):
    name: str
    asname: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class WithItem(SyntaxNode):
    context_expr: Expr
    optional_vars: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchCase(SyntaxNode):
    pattern: Pattern
    guard: Expr | None
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class Pattern(SpannedNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchValue(Pattern):
    value: Expr


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchSingleton(Pattern):
    value: LiteralValue


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchSequence(Pattern):
    patterns: tuple[Pattern, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchMapping(Pattern):
    keys: tuple[Expr, ...]
    patterns: tuple[Pattern, ...]
    rest: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchClass(Pattern):
    cls: Expr
    patterns: tuple[Pattern, ...]
    kwd_attrs: tuple[str, ...]
    kwd_patterns: tuple[Pattern, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchStar(Pattern):
    name: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchAs(Pattern):
    pattern: Pattern | None
    name: str | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class MatchOr(Pattern):
    patterns: tuple[Pattern, ...]


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TypeIgnoreNode(SyntaxNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TypeIgnore(TypeIgnoreNode):
    lineno: int
    tag: str


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TypeParam(SpannedNode):
    pass


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TypeVar(TypeParam):
    name: str
    bound: Expr | None
    default_value: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class ParamSpec(TypeParam):
    name: str
    default_value: Expr | None


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TypeVarTuple(TypeParam):
    name: str
    default_value: Expr | None


GRAMMAR: dict[str, type[SyntaxNode]] = {
    "mod": ModuleNode,
    "Module": Module,
    "Interactive": Interactive,
    "Expression": Expression,
    "FunctionType": FunctionType,
    "stmt": Stmt,
    "FunctionDef": FunctionDef,
    "AsyncFunctionDef": AsyncFunctionDef,
    "ClassDef": ClassDef,
    "Return": Return,
    "Delete": Delete,
    "Assign": Assign,
    "TypeAlias": TypeAlias,
    "AugAssign": AugAssign,
    "AnnAssign": AnnAssign,
    "For": For,
    "AsyncFor": AsyncFor,
    "While": While,
    "If": If,
    "With": With,
    "AsyncWith": AsyncWith,
    "Match": Match,
    "Raise": Raise,
    "Try": Try,
    "TryStar": TryStar,
    "Assert": Assert,
    "Import": Import,
    "ImportFrom": ImportFrom,
    "Global": Global,
    "Nonlocal": Nonlocal,
    "Expr": ExprStmt,
    "Pass": Pass,
    "Break": Break,
    "Continue": Continue,
    "expr": Expr,
    "BoolOp": BoolOp,
    "NamedExpr": NamedExpr,
    "BinOp": BinOp,
    "UnaryOp": UnaryOp,
    "Lambda": Lambda,
    "IfExp": IfExp,
    "Dict": Dict,
    "Set": Set,
    "ListComp": ListComp,
    "SetComp": SetComp,
    "DictComp": DictComp,
    "GeneratorExp": GeneratorExp,
    "Await": Await,
    "Yield": Yield,
    "YieldFrom": YieldFrom,
    "Compare": Compare,
    "Call": Call,
    "FormattedValue": FormattedValue,
    "Interpolation": Interpolation,
    "JoinedStr": JoinedStr,
    "TemplateStr": TemplateStr,
    "Constant": Constant,
    "Attribute": Attribute,
    "Subscript": Subscript,
    "Starred": Starred,
    "Name": Name,
    "List": List,
    "Tuple": Tuple,
    "Slice": Slice,
    "expr_context": ExprContext,
    "Load": Load,
    "Store": Store,
    "Del": Del,
    "boolop": BooleanOperator,
    "And": And,
    "Or": Or,
    "operator": Operator,
    "Add": Add,
    "Sub": Sub,
    "Mult": Mult,
    "MatMult": MatMult,
    "Div": Div,
    "Mod": Mod,
    "Pow": Pow,
    "LShift": LShift,
    "RShift": RShift,
    "BitOr": BitOr,
    "BitXor": BitXor,
    "BitAnd": BitAnd,
    "FloorDiv": FloorDiv,
    "unaryop": UnaryOperator,
    "Invert": Invert,
    "Not": Not,
    "UAdd": UAdd,
    "USub": USub,
    "cmpop": ComparisonOperator,
    "Eq": Eq,
    "NotEq": NotEq,
    "Lt": Lt,
    "LtE": LtE,
    "Gt": Gt,
    "GtE": GtE,
    "Is": Is,
    "IsNot": IsNot,
    "In": In,
    "NotIn": NotIn,
    "comprehension": Comprehension,
    "excepthandler": ExceptionHandler,
    "ExceptHandler": ExceptHandler,
    "arguments": Arguments,
    "arg": Arg,
    "keyword": Keyword,
    "alias": Alias,
    "withitem": WithItem,
    "match_case": MatchCase,
    "pattern": Pattern,
    "MatchValue": MatchValue,
    "MatchSingleton": MatchSingleton,
    "MatchSequence": MatchSequence,
    "MatchMapping": MatchMapping,
    "MatchClass": MatchClass,
    "MatchStar": MatchStar,
    "MatchAs": MatchAs,
    "MatchOr": MatchOr,
    "type_ignore": TypeIgnoreNode,
    "TypeIgnore": TypeIgnore,
    "type_param": TypeParam,
    "TypeVar": TypeVar,
    "ParamSpec": ParamSpec,
    "TypeVarTuple": TypeVarTuple,
}
"""The type of each grammar name."""
__all__ = [
    "Add",
    "Alias",
    "And",
    "AnnAssign",
    "Arg",
    "Arguments",
    "Assert",
    "Assign",
    "AsyncFor",
    "AsyncFunctionDef",
    "AsyncWith",
    "Attribute",
    "AugAssign",
    "Await",
    "BinOp",
    "BitAnd",
    "BitOr",
    "BitXor",
    "BoolOp",
    "BooleanOperator",
    "Break",
    "Call",
    "ClassDef",
    "Compare",
    "ComparisonOperator",
    "Comprehension",
    "Constant",
    "Continue",
    "Del",
    "Delete",
    "Dict",
    "DictComp",
    "Div",
    "Eq",
    "ExceptHandler",
    "ExceptionHandler",
    "Expr",
    "ExprContext",
    "ExprStmt",
    "Expression",
    "FloorDiv",
    "For",
    "FormattedValue",
    "FunctionDef",
    "FunctionType",
    "GeneratorExp",
    "Global",
    "Gt",
    "GtE",
    "If",
    "IfExp",
    "Import",
    "ImportFrom",
    "In",
    "Interactive",
    "Interpolation",
    "Invert",
    "Is",
    "IsNot",
    "JoinedStr",
    "Keyword",
    "LShift",
    "Lambda",
    "List",
    "ListComp",
    "LiteralValue",
    "Load",
    "Lt",
    "LtE",
    "MatMult",
    "Match",
    "MatchAs",
    "MatchCase",
    "MatchClass",
    "MatchMapping",
    "MatchOr",
    "MatchSequence",
    "MatchSingleton",
    "MatchStar",
    "MatchValue",
    "Mod",
    "Module",
    "ModuleNode",
    "Mult",
    "Name",
    "NamedExpr",
    "Nonlocal",
    "Not",
    "NotEq",
    "NotIn",
    "Operator",
    "Or",
    "ParamSpec",
    "Pass",
    "Pattern",
    "Pow",
    "RShift",
    "Raise",
    "Return",
    "Set",
    "SetComp",
    "Slice",
    "SpannedNode",
    "Starred",
    "Stmt",
    "Store",
    "Sub",
    "Subscript",
    "SyntaxNode",
    "TemplateStr",
    "Try",
    "TryStar",
    "Tuple",
    "TypeAlias",
    "TypeIgnore",
    "TypeIgnoreNode",
    "TypeParam",
    "TypeVar",
    "TypeVarTuple",
    "UAdd",
    "USub",
    "UnaryOp",
    "UnaryOperator",
    "While",
    "With",
    "WithItem",
    "Yield",
    "YieldFrom",
]
