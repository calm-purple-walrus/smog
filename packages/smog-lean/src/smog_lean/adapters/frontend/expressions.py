"""Read the core expression constructors emitted by the Lean helper."""

from collections.abc import Callable

from smog_lean.adapters.frontend.json_values import array, boolean, natural, obj, string, tagged
from smog_lean.domain import expressions as e


def _table[T](value: object, decode: Callable[[list[object], Callable[[object], T]], T]) -> T:
    nodes: list[T] = []

    def child(index: object) -> T:
        i = natural(index)
        if i >= len(nodes):
            raise ValueError(f"expected a previous node, got {i} at row {len(nodes)}")
        return nodes[i]

    for row in array(value):
        nodes.append(decode(array(row), child))
    if not nodes:
        raise ValueError("empty Lean node table")
    return nodes[-1]


def _level(row: list[object], child: Callable[[object], e.Level]) -> e.Level:
    match row:
        case ["zero"]:
            return e.Zero()
        case ["succ", previous]:
            return e.Succ(child(previous))
        case ["max", left, right]:
            return e.Max(child(left), child(right))
        case ["imax", left, right]:
            return e.IMax(child(left), child(right))
        case ["param", name]:
            return e.LevelParam(string(name))
        case ["mvar", name]:
            return e.LevelMVar(string(name))
        case _:
            raise ValueError("invalid Lean universe level row")


def metadata(value: object) -> e.MetadataEntry:
    raw_key, data = array(value)
    key = string(raw_key)
    kind, payload = tagged(data)
    match kind:
        case "string" | "syntax" | "name":
            return e.MetadataEntry(key, kind, string(payload))
        case "nat":
            return e.MetadataEntry(key, kind, natural(payload))
        case "int" if type(payload) is int:
            return e.MetadataEntry(key, kind, payload)
        case "bool":
            return e.MetadataEntry(key, kind, boolean(payload))
        case _:
            raise ValueError(f"invalid Lean metadata {kind}")


_BINDERS = {
    "default": e.BinderKind.EXPLICIT,
    "implicit": e.BinderKind.IMPLICIT,
    "strictImplicit": e.BinderKind.STRICT_IMPLICIT,
    "instImplicit": e.BinderKind.INSTANCE_IMPLICIT,
}


def _expr(row: list[object], child: Callable[[object], e.Expr]) -> e.Expr:
    match row:
        case ["bvar", index]:
            return e.BVar(natural(index))
        case ["fvar", name]:
            return e.FVar(string(name))
        case ["mvar", name]:
            return e.MVar(string(name))
        case ["const", name, levels]:
            return e.Const(string(name), tuple(_table(level, _level) for level in array(levels)))
        case ["sort", level]:
            return e.Sort(_table(level, _level))
        case ["app", function, argument]:
            return e.App(child(function), child(argument))
        case ["lam" | "forallE" as tag, name, binder, typ, body]:
            constructor = e.Lam if tag == "lam" else e.Forall
            return constructor(string(name), child(typ), child(body), _BINDERS[string(binder)])
        case ["letE", name, nondep, typ, value, body]:
            return e.Let(string(name), child(typ), child(value), child(body), boolean(nondep))
        case ["lit", literal]:
            tag, payload = tagged(literal)
            val = obj(payload)["val"]
            if tag == "natVal":
                return e.Lit(natural(val))
            if tag == "strVal":
                return e.Lit(string(val))
            raise ValueError(f"unknown Lean literal {tag}")
        case ["mdata", entries, expr]:
            return e.MData(tuple(map(metadata, array(entries))), child(expr))
        case ["proj", name, index, struct]:
            return e.Proj(string(name), natural(index), child(struct))
        case _:
            raise ValueError("invalid Lean expression row")


def expression(value: object) -> e.Expr:
    return _table(value, _expr)
