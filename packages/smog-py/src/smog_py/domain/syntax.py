"""Read-only Python syntax views. Generated from CPython v3.14.0 by scripts/generate_syntax.py."""

from __future__ import annotations

from typing import cast

from smog_py.domain._syntax import LiteralValue, SpannedNode, SyntaxNode


class ModuleNode(SyntaxNode, grammar="mod"):
    __slots__ = ()


class Module(ModuleNode, grammar="Module"):
    __slots__ = ()
    __match_args__ = ("body", "type_ignores")

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def type_ignores(self) -> tuple[TypeIgnoreNode, ...]:
        return cast("tuple[TypeIgnoreNode, ...]", self._field("type_ignores"))


class Interactive(ModuleNode, grammar="Interactive"):
    __slots__ = ()
    __match_args__ = ("body",)

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))


class Expression(ModuleNode, grammar="Expression"):
    __slots__ = ()
    __match_args__ = ("body",)

    @property
    def body(self) -> Expr:
        return cast("Expr", self._field("body"))


class FunctionType(ModuleNode, grammar="FunctionType"):
    __slots__ = ()
    __match_args__ = ("argtypes", "returns")

    @property
    def argtypes(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("argtypes"))

    @property
    def returns(self) -> Expr:
        return cast("Expr", self._field("returns"))


class Stmt(SpannedNode, grammar="stmt"):
    __slots__ = ()


class FunctionDef(Stmt, grammar="FunctionDef"):
    __slots__ = ()
    __match_args__ = ("name", "args", "body", "decorator_list", "returns", "type_comment", "type_params")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def args(self) -> Arguments:
        return cast("Arguments", self._field("args"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def decorator_list(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("decorator_list"))

    @property
    def returns(self) -> Expr | None:
        return cast("Expr | None", self._field("returns"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))

    @property
    def type_params(self) -> tuple[TypeParam, ...]:
        return cast("tuple[TypeParam, ...]", self._field("type_params"))


class AsyncFunctionDef(Stmt, grammar="AsyncFunctionDef"):
    __slots__ = ()
    __match_args__ = ("name", "args", "body", "decorator_list", "returns", "type_comment", "type_params")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def args(self) -> Arguments:
        return cast("Arguments", self._field("args"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def decorator_list(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("decorator_list"))

    @property
    def returns(self) -> Expr | None:
        return cast("Expr | None", self._field("returns"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))

    @property
    def type_params(self) -> tuple[TypeParam, ...]:
        return cast("tuple[TypeParam, ...]", self._field("type_params"))


class ClassDef(Stmt, grammar="ClassDef"):
    __slots__ = ()
    __match_args__ = ("name", "bases", "keywords", "body", "decorator_list", "type_params")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def bases(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("bases"))

    @property
    def keywords(self) -> tuple[Keyword, ...]:
        return cast("tuple[Keyword, ...]", self._field("keywords"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def decorator_list(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("decorator_list"))

    @property
    def type_params(self) -> tuple[TypeParam, ...]:
        return cast("tuple[TypeParam, ...]", self._field("type_params"))


class Return(Stmt, grammar="Return"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> Expr | None:
        return cast("Expr | None", self._field("value"))


class Delete(Stmt, grammar="Delete"):
    __slots__ = ()
    __match_args__ = ("targets",)

    @property
    def targets(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("targets"))


class Assign(Stmt, grammar="Assign"):
    __slots__ = ()
    __match_args__ = ("targets", "value", "type_comment")

    @property
    def targets(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("targets"))

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))


class TypeAlias(Stmt, grammar="TypeAlias"):
    __slots__ = ()
    __match_args__ = ("name", "type_params", "value")

    @property
    def name(self) -> Expr:
        return cast("Expr", self._field("name"))

    @property
    def type_params(self) -> tuple[TypeParam, ...]:
        return cast("tuple[TypeParam, ...]", self._field("type_params"))

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class AugAssign(Stmt, grammar="AugAssign"):
    __slots__ = ()
    __match_args__ = ("target", "op", "value")

    @property
    def target(self) -> Expr:
        return cast("Expr", self._field("target"))

    @property
    def op(self) -> Operator:
        return cast("Operator", self._field("op"))

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class AnnAssign(Stmt, grammar="AnnAssign"):
    __slots__ = ()
    __match_args__ = ("target", "annotation", "value", "simple")

    @property
    def target(self) -> Expr:
        return cast("Expr", self._field("target"))

    @property
    def annotation(self) -> Expr:
        return cast("Expr", self._field("annotation"))

    @property
    def value(self) -> Expr | None:
        return cast("Expr | None", self._field("value"))

    @property
    def simple(self) -> int:
        return cast("int", self._field("simple"))


class For(Stmt, grammar="For"):
    __slots__ = ()
    __match_args__ = ("target", "iter", "body", "orelse", "type_comment")

    @property
    def target(self) -> Expr:
        return cast("Expr", self._field("target"))

    @property
    def iter(self) -> Expr:
        return cast("Expr", self._field("iter"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def orelse(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("orelse"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))


class AsyncFor(Stmt, grammar="AsyncFor"):
    __slots__ = ()
    __match_args__ = ("target", "iter", "body", "orelse", "type_comment")

    @property
    def target(self) -> Expr:
        return cast("Expr", self._field("target"))

    @property
    def iter(self) -> Expr:
        return cast("Expr", self._field("iter"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def orelse(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("orelse"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))


class While(Stmt, grammar="While"):
    __slots__ = ()
    __match_args__ = ("test", "body", "orelse")

    @property
    def test(self) -> Expr:
        return cast("Expr", self._field("test"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def orelse(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("orelse"))


class If(Stmt, grammar="If"):
    __slots__ = ()
    __match_args__ = ("test", "body", "orelse")

    @property
    def test(self) -> Expr:
        return cast("Expr", self._field("test"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def orelse(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("orelse"))


class With(Stmt, grammar="With"):
    __slots__ = ()
    __match_args__ = ("items", "body", "type_comment")

    @property
    def items(self) -> tuple[WithItem, ...]:
        return cast("tuple[WithItem, ...]", self._field("items"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))


class AsyncWith(Stmt, grammar="AsyncWith"):
    __slots__ = ()
    __match_args__ = ("items", "body", "type_comment")

    @property
    def items(self) -> tuple[WithItem, ...]:
        return cast("tuple[WithItem, ...]", self._field("items"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))


class Match(Stmt, grammar="Match"):
    __slots__ = ()
    __match_args__ = ("subject", "cases")

    @property
    def subject(self) -> Expr:
        return cast("Expr", self._field("subject"))

    @property
    def cases(self) -> tuple[MatchCase, ...]:
        return cast("tuple[MatchCase, ...]", self._field("cases"))


class Raise(Stmt, grammar="Raise"):
    __slots__ = ()
    __match_args__ = ("exc", "cause")

    @property
    def exc(self) -> Expr | None:
        return cast("Expr | None", self._field("exc"))

    @property
    def cause(self) -> Expr | None:
        return cast("Expr | None", self._field("cause"))


class Try(Stmt, grammar="Try"):
    __slots__ = ()
    __match_args__ = ("body", "handlers", "orelse", "finalbody")

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def handlers(self) -> tuple[ExceptionHandler, ...]:
        return cast("tuple[ExceptionHandler, ...]", self._field("handlers"))

    @property
    def orelse(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("orelse"))

    @property
    def finalbody(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("finalbody"))


class TryStar(Stmt, grammar="TryStar"):
    __slots__ = ()
    __match_args__ = ("body", "handlers", "orelse", "finalbody")

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))

    @property
    def handlers(self) -> tuple[ExceptionHandler, ...]:
        return cast("tuple[ExceptionHandler, ...]", self._field("handlers"))

    @property
    def orelse(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("orelse"))

    @property
    def finalbody(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("finalbody"))


class Assert(Stmt, grammar="Assert"):
    __slots__ = ()
    __match_args__ = ("test", "msg")

    @property
    def test(self) -> Expr:
        return cast("Expr", self._field("test"))

    @property
    def msg(self) -> Expr | None:
        return cast("Expr | None", self._field("msg"))


class Import(Stmt, grammar="Import"):
    __slots__ = ()
    __match_args__ = ("names",)

    @property
    def names(self) -> tuple[Alias, ...]:
        return cast("tuple[Alias, ...]", self._field("names"))


class ImportFrom(Stmt, grammar="ImportFrom"):
    __slots__ = ()
    __match_args__ = ("module", "names", "level")

    @property
    def module(self) -> str | None:
        return cast("str | None", self._field("module"))

    @property
    def names(self) -> tuple[Alias, ...]:
        return cast("tuple[Alias, ...]", self._field("names"))

    @property
    def level(self) -> int | None:
        return cast("int | None", self._field("level"))


class Global(Stmt, grammar="Global"):
    __slots__ = ()
    __match_args__ = ("names",)

    @property
    def names(self) -> tuple[str, ...]:
        return cast("tuple[str, ...]", self._field("names"))


class Nonlocal(Stmt, grammar="Nonlocal"):
    __slots__ = ()
    __match_args__ = ("names",)

    @property
    def names(self) -> tuple[str, ...]:
        return cast("tuple[str, ...]", self._field("names"))


class ExprStmt(Stmt, grammar="Expr"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class Pass(Stmt, grammar="Pass"):
    __slots__ = ()


class Break(Stmt, grammar="Break"):
    __slots__ = ()


class Continue(Stmt, grammar="Continue"):
    __slots__ = ()


class Expr(SpannedNode, grammar="expr"):
    __slots__ = ()


class BoolOp(Expr, grammar="BoolOp"):
    __slots__ = ()
    __match_args__ = ("op", "values")

    @property
    def op(self) -> BooleanOperator:
        return cast("BooleanOperator", self._field("op"))

    @property
    def values(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("values"))


class NamedExpr(Expr, grammar="NamedExpr"):
    __slots__ = ()
    __match_args__ = ("target", "value")

    @property
    def target(self) -> Expr:
        return cast("Expr", self._field("target"))

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class BinOp(Expr, grammar="BinOp"):
    __slots__ = ()
    __match_args__ = ("left", "op", "right")

    @property
    def left(self) -> Expr:
        return cast("Expr", self._field("left"))

    @property
    def op(self) -> Operator:
        return cast("Operator", self._field("op"))

    @property
    def right(self) -> Expr:
        return cast("Expr", self._field("right"))


class UnaryOp(Expr, grammar="UnaryOp"):
    __slots__ = ()
    __match_args__ = ("op", "operand")

    @property
    def op(self) -> UnaryOperator:
        return cast("UnaryOperator", self._field("op"))

    @property
    def operand(self) -> Expr:
        return cast("Expr", self._field("operand"))


class Lambda(Expr, grammar="Lambda"):
    __slots__ = ()
    __match_args__ = ("args", "body")

    @property
    def args(self) -> Arguments:
        return cast("Arguments", self._field("args"))

    @property
    def body(self) -> Expr:
        return cast("Expr", self._field("body"))


class IfExp(Expr, grammar="IfExp"):
    __slots__ = ()
    __match_args__ = ("test", "body", "orelse")

    @property
    def test(self) -> Expr:
        return cast("Expr", self._field("test"))

    @property
    def body(self) -> Expr:
        return cast("Expr", self._field("body"))

    @property
    def orelse(self) -> Expr:
        return cast("Expr", self._field("orelse"))


class Dict(Expr, grammar="Dict"):
    __slots__ = ()
    __match_args__ = ("keys", "values")

    @property
    def keys(self) -> tuple[Expr | None, ...]:
        return cast("tuple[Expr | None, ...]", self._field("keys"))

    @property
    def values(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("values"))


class Set(Expr, grammar="Set"):
    __slots__ = ()
    __match_args__ = ("elts",)

    @property
    def elts(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("elts"))


class ListComp(Expr, grammar="ListComp"):
    __slots__ = ()
    __match_args__ = ("elt", "generators")

    @property
    def elt(self) -> Expr:
        return cast("Expr", self._field("elt"))

    @property
    def generators(self) -> tuple[Comprehension, ...]:
        return cast("tuple[Comprehension, ...]", self._field("generators"))


class SetComp(Expr, grammar="SetComp"):
    __slots__ = ()
    __match_args__ = ("elt", "generators")

    @property
    def elt(self) -> Expr:
        return cast("Expr", self._field("elt"))

    @property
    def generators(self) -> tuple[Comprehension, ...]:
        return cast("tuple[Comprehension, ...]", self._field("generators"))


class DictComp(Expr, grammar="DictComp"):
    __slots__ = ()
    __match_args__ = ("key", "value", "generators")

    @property
    def key(self) -> Expr:
        return cast("Expr", self._field("key"))

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def generators(self) -> tuple[Comprehension, ...]:
        return cast("tuple[Comprehension, ...]", self._field("generators"))


class GeneratorExp(Expr, grammar="GeneratorExp"):
    __slots__ = ()
    __match_args__ = ("elt", "generators")

    @property
    def elt(self) -> Expr:
        return cast("Expr", self._field("elt"))

    @property
    def generators(self) -> tuple[Comprehension, ...]:
        return cast("tuple[Comprehension, ...]", self._field("generators"))


class Await(Expr, grammar="Await"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class Yield(Expr, grammar="Yield"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> Expr | None:
        return cast("Expr | None", self._field("value"))


class YieldFrom(Expr, grammar="YieldFrom"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class Compare(Expr, grammar="Compare"):
    __slots__ = ()
    __match_args__ = ("left", "ops", "comparators")

    @property
    def left(self) -> Expr:
        return cast("Expr", self._field("left"))

    @property
    def ops(self) -> tuple[ComparisonOperator, ...]:
        return cast("tuple[ComparisonOperator, ...]", self._field("ops"))

    @property
    def comparators(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("comparators"))


class Call(Expr, grammar="Call"):
    __slots__ = ()
    __match_args__ = ("func", "args", "keywords")

    @property
    def func(self) -> Expr:
        return cast("Expr", self._field("func"))

    @property
    def args(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("args"))

    @property
    def keywords(self) -> tuple[Keyword, ...]:
        return cast("tuple[Keyword, ...]", self._field("keywords"))


class FormattedValue(Expr, grammar="FormattedValue"):
    __slots__ = ()
    __match_args__ = ("value", "conversion", "format_spec")

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def conversion(self) -> int:
        return cast("int", self._field("conversion"))

    @property
    def format_spec(self) -> Expr | None:
        return cast("Expr | None", self._field("format_spec"))


class Interpolation(Expr, grammar="Interpolation"):
    __slots__ = ()
    __match_args__ = ("value", "str", "conversion", "format_spec")

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def str(self) -> str | None:
        return cast("str | None", self._field("str"))

    @property
    def conversion(self) -> int:
        return cast("int", self._field("conversion"))

    @property
    def format_spec(self) -> Expr | None:
        return cast("Expr | None", self._field("format_spec"))


class JoinedStr(Expr, grammar="JoinedStr"):
    __slots__ = ()
    __match_args__ = ("values",)

    @property
    def values(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("values"))


class TemplateStr(Expr, grammar="TemplateStr"):
    __slots__ = ()
    __match_args__ = ("values",)

    @property
    def values(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("values"))


class Constant(Expr, grammar="Constant"):
    __slots__ = ()
    __match_args__ = ("value", "kind")

    @property
    def value(self) -> LiteralValue:
        return cast("LiteralValue", self._field("value"))

    @property
    def kind(self) -> str | None:
        return cast("str | None", self._field("kind"))


class Attribute(Expr, grammar="Attribute"):
    __slots__ = ()
    __match_args__ = ("value", "attr", "ctx")

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def attr(self) -> str:
        return cast("str", self._field("attr"))

    @property
    def ctx(self) -> ExprContext:
        return cast("ExprContext", self._field("ctx"))


class Subscript(Expr, grammar="Subscript"):
    __slots__ = ()
    __match_args__ = ("value", "slice", "ctx")

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def slice(self) -> Expr:
        return cast("Expr", self._field("slice"))

    @property
    def ctx(self) -> ExprContext:
        return cast("ExprContext", self._field("ctx"))


class Starred(Expr, grammar="Starred"):
    __slots__ = ()
    __match_args__ = ("value", "ctx")

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))

    @property
    def ctx(self) -> ExprContext:
        return cast("ExprContext", self._field("ctx"))


class Name(Expr, grammar="Name"):
    __slots__ = ()
    __match_args__ = ("id", "ctx")

    @property
    def id(self) -> str:
        return cast("str", self._field("id"))

    @property
    def ctx(self) -> ExprContext:
        return cast("ExprContext", self._field("ctx"))


class List(Expr, grammar="List"):
    __slots__ = ()
    __match_args__ = ("elts", "ctx")

    @property
    def elts(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("elts"))

    @property
    def ctx(self) -> ExprContext:
        return cast("ExprContext", self._field("ctx"))


class Tuple(Expr, grammar="Tuple"):
    __slots__ = ()
    __match_args__ = ("elts", "ctx")

    @property
    def elts(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("elts"))

    @property
    def ctx(self) -> ExprContext:
        return cast("ExprContext", self._field("ctx"))


class Slice(Expr, grammar="Slice"):
    __slots__ = ()
    __match_args__ = ("lower", "upper", "step")

    @property
    def lower(self) -> Expr | None:
        return cast("Expr | None", self._field("lower"))

    @property
    def upper(self) -> Expr | None:
        return cast("Expr | None", self._field("upper"))

    @property
    def step(self) -> Expr | None:
        return cast("Expr | None", self._field("step"))


class ExprContext(SyntaxNode, grammar="expr_context"):
    __slots__ = ()


class Load(ExprContext, grammar="Load"):
    __slots__ = ()


class Store(ExprContext, grammar="Store"):
    __slots__ = ()


class Del(ExprContext, grammar="Del"):
    __slots__ = ()


class BooleanOperator(SyntaxNode, grammar="boolop"):
    __slots__ = ()


class And(BooleanOperator, grammar="And"):
    __slots__ = ()


class Or(BooleanOperator, grammar="Or"):
    __slots__ = ()


class Operator(SyntaxNode, grammar="operator"):
    __slots__ = ()


class Add(Operator, grammar="Add"):
    __slots__ = ()


class Sub(Operator, grammar="Sub"):
    __slots__ = ()


class Mult(Operator, grammar="Mult"):
    __slots__ = ()


class MatMult(Operator, grammar="MatMult"):
    __slots__ = ()


class Div(Operator, grammar="Div"):
    __slots__ = ()


class Mod(Operator, grammar="Mod"):
    __slots__ = ()


class Pow(Operator, grammar="Pow"):
    __slots__ = ()


class LShift(Operator, grammar="LShift"):
    __slots__ = ()


class RShift(Operator, grammar="RShift"):
    __slots__ = ()


class BitOr(Operator, grammar="BitOr"):
    __slots__ = ()


class BitXor(Operator, grammar="BitXor"):
    __slots__ = ()


class BitAnd(Operator, grammar="BitAnd"):
    __slots__ = ()


class FloorDiv(Operator, grammar="FloorDiv"):
    __slots__ = ()


class UnaryOperator(SyntaxNode, grammar="unaryop"):
    __slots__ = ()


class Invert(UnaryOperator, grammar="Invert"):
    __slots__ = ()


class Not(UnaryOperator, grammar="Not"):
    __slots__ = ()


class UAdd(UnaryOperator, grammar="UAdd"):
    __slots__ = ()


class USub(UnaryOperator, grammar="USub"):
    __slots__ = ()


class ComparisonOperator(SyntaxNode, grammar="cmpop"):
    __slots__ = ()


class Eq(ComparisonOperator, grammar="Eq"):
    __slots__ = ()


class NotEq(ComparisonOperator, grammar="NotEq"):
    __slots__ = ()


class Lt(ComparisonOperator, grammar="Lt"):
    __slots__ = ()


class LtE(ComparisonOperator, grammar="LtE"):
    __slots__ = ()


class Gt(ComparisonOperator, grammar="Gt"):
    __slots__ = ()


class GtE(ComparisonOperator, grammar="GtE"):
    __slots__ = ()


class Is(ComparisonOperator, grammar="Is"):
    __slots__ = ()


class IsNot(ComparisonOperator, grammar="IsNot"):
    __slots__ = ()


class In(ComparisonOperator, grammar="In"):
    __slots__ = ()


class NotIn(ComparisonOperator, grammar="NotIn"):
    __slots__ = ()


class Comprehension(SyntaxNode, grammar="comprehension"):
    __slots__ = ()
    __match_args__ = ("target", "iter", "ifs", "is_async")

    @property
    def target(self) -> Expr:
        return cast("Expr", self._field("target"))

    @property
    def iter(self) -> Expr:
        return cast("Expr", self._field("iter"))

    @property
    def ifs(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("ifs"))

    @property
    def is_async(self) -> int:
        return cast("int", self._field("is_async"))


class ExceptionHandler(SpannedNode, grammar="excepthandler"):
    __slots__ = ()


class ExceptHandler(ExceptionHandler, grammar="ExceptHandler"):
    __slots__ = ()
    __match_args__ = ("type", "name", "body")

    @property
    def type(self) -> Expr | None:
        return cast("Expr | None", self._field("type"))

    @property
    def name(self) -> str | None:
        return cast("str | None", self._field("name"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))


class Arguments(SyntaxNode, grammar="arguments"):
    __slots__ = ()
    __match_args__ = ("posonlyargs", "args", "vararg", "kwonlyargs", "kw_defaults", "kwarg", "defaults")

    @property
    def posonlyargs(self) -> tuple[Arg, ...]:
        return cast("tuple[Arg, ...]", self._field("posonlyargs"))

    @property
    def args(self) -> tuple[Arg, ...]:
        return cast("tuple[Arg, ...]", self._field("args"))

    @property
    def vararg(self) -> Arg | None:
        return cast("Arg | None", self._field("vararg"))

    @property
    def kwonlyargs(self) -> tuple[Arg, ...]:
        return cast("tuple[Arg, ...]", self._field("kwonlyargs"))

    @property
    def kw_defaults(self) -> tuple[Expr | None, ...]:
        return cast("tuple[Expr | None, ...]", self._field("kw_defaults"))

    @property
    def kwarg(self) -> Arg | None:
        return cast("Arg | None", self._field("kwarg"))

    @property
    def defaults(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("defaults"))


class Arg(SpannedNode, grammar="arg"):
    __slots__ = ()
    __match_args__ = ("arg", "annotation", "type_comment")

    @property
    def arg(self) -> str:
        return cast("str", self._field("arg"))

    @property
    def annotation(self) -> Expr | None:
        return cast("Expr | None", self._field("annotation"))

    @property
    def type_comment(self) -> str | None:
        return cast("str | None", self._field("type_comment"))


class Keyword(SpannedNode, grammar="keyword"):
    __slots__ = ()
    __match_args__ = ("arg", "value")

    @property
    def arg(self) -> str | None:
        return cast("str | None", self._field("arg"))

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class Alias(SpannedNode, grammar="alias"):
    __slots__ = ()
    __match_args__ = ("name", "asname")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def asname(self) -> str | None:
        return cast("str | None", self._field("asname"))


class WithItem(SyntaxNode, grammar="withitem"):
    __slots__ = ()
    __match_args__ = ("context_expr", "optional_vars")

    @property
    def context_expr(self) -> Expr:
        return cast("Expr", self._field("context_expr"))

    @property
    def optional_vars(self) -> Expr | None:
        return cast("Expr | None", self._field("optional_vars"))


class MatchCase(SyntaxNode, grammar="match_case"):
    __slots__ = ()
    __match_args__ = ("pattern", "guard", "body")

    @property
    def pattern(self) -> Pattern:
        return cast("Pattern", self._field("pattern"))

    @property
    def guard(self) -> Expr | None:
        return cast("Expr | None", self._field("guard"))

    @property
    def body(self) -> tuple[Stmt, ...]:
        return cast("tuple[Stmt, ...]", self._field("body"))


class Pattern(SpannedNode, grammar="pattern"):
    __slots__ = ()


class MatchValue(Pattern, grammar="MatchValue"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> Expr:
        return cast("Expr", self._field("value"))


class MatchSingleton(Pattern, grammar="MatchSingleton"):
    __slots__ = ()
    __match_args__ = ("value",)

    @property
    def value(self) -> LiteralValue:
        return cast("LiteralValue", self._field("value"))


class MatchSequence(Pattern, grammar="MatchSequence"):
    __slots__ = ()
    __match_args__ = ("patterns",)

    @property
    def patterns(self) -> tuple[Pattern, ...]:
        return cast("tuple[Pattern, ...]", self._field("patterns"))


class MatchMapping(Pattern, grammar="MatchMapping"):
    __slots__ = ()
    __match_args__ = ("keys", "patterns", "rest")

    @property
    def keys(self) -> tuple[Expr, ...]:
        return cast("tuple[Expr, ...]", self._field("keys"))

    @property
    def patterns(self) -> tuple[Pattern, ...]:
        return cast("tuple[Pattern, ...]", self._field("patterns"))

    @property
    def rest(self) -> str | None:
        return cast("str | None", self._field("rest"))


class MatchClass(Pattern, grammar="MatchClass"):
    __slots__ = ()
    __match_args__ = ("cls", "patterns", "kwd_attrs", "kwd_patterns")

    @property
    def cls(self) -> Expr:
        return cast("Expr", self._field("cls"))

    @property
    def patterns(self) -> tuple[Pattern, ...]:
        return cast("tuple[Pattern, ...]", self._field("patterns"))

    @property
    def kwd_attrs(self) -> tuple[str, ...]:
        return cast("tuple[str, ...]", self._field("kwd_attrs"))

    @property
    def kwd_patterns(self) -> tuple[Pattern, ...]:
        return cast("tuple[Pattern, ...]", self._field("kwd_patterns"))


class MatchStar(Pattern, grammar="MatchStar"):
    __slots__ = ()
    __match_args__ = ("name",)

    @property
    def name(self) -> str | None:
        return cast("str | None", self._field("name"))


class MatchAs(Pattern, grammar="MatchAs"):
    __slots__ = ()
    __match_args__ = ("pattern", "name")

    @property
    def pattern(self) -> Pattern | None:
        return cast("Pattern | None", self._field("pattern"))

    @property
    def name(self) -> str | None:
        return cast("str | None", self._field("name"))


class MatchOr(Pattern, grammar="MatchOr"):
    __slots__ = ()
    __match_args__ = ("patterns",)

    @property
    def patterns(self) -> tuple[Pattern, ...]:
        return cast("tuple[Pattern, ...]", self._field("patterns"))


class TypeIgnoreNode(SyntaxNode, grammar="type_ignore"):
    __slots__ = ()


class TypeIgnore(TypeIgnoreNode, grammar="TypeIgnore"):
    __slots__ = ()
    __match_args__ = ("lineno", "tag")

    @property
    def lineno(self) -> int:
        return cast("int", self._field("lineno"))

    @property
    def tag(self) -> str:
        return cast("str", self._field("tag"))


class TypeParam(SpannedNode, grammar="type_param"):
    __slots__ = ()


class TypeVar(TypeParam, grammar="TypeVar"):
    __slots__ = ()
    __match_args__ = ("name", "bound", "default_value")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def bound(self) -> Expr | None:
        return cast("Expr | None", self._field("bound"))

    @property
    def default_value(self) -> Expr | None:
        return cast("Expr | None", self._field("default_value"))


class ParamSpec(TypeParam, grammar="ParamSpec"):
    __slots__ = ()
    __match_args__ = ("name", "default_value")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def default_value(self) -> Expr | None:
        return cast("Expr | None", self._field("default_value"))


class TypeVarTuple(TypeParam, grammar="TypeVarTuple"):
    __slots__ = ()
    __match_args__ = ("name", "default_value")

    @property
    def name(self) -> str:
        return cast("str", self._field("name"))

    @property
    def default_value(self) -> Expr | None:
        return cast("Expr | None", self._field("default_value"))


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
