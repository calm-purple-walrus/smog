"""Read the core expression constructors emitted by the Lean helper."""

from smog_lean.adapters.frontend.json_values import array, boolean, natural, obj, string, tagged
from smog_lean.domain import expressions as e


def level(value: object) -> e.Level:
    if value == "zero":
        return e.Zero()
    kind, data = tagged(value)
    match kind:
        case "succ":
            return e.Succ(level(data))
        case "max" | "imax":
            left, right = array(data)
            return (e.Max if kind == "max" else e.IMax)(level(left), level(right))
        case "param":
            return e.LevelParam(string(data))
        case "mvar":
            return e.LevelMVar(string(obj(data)["name"]))
        case _:
            raise ValueError(f"unknown Lean level {kind}")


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


def expression(value: object) -> e.Expr:
    kind, data = tagged(value)
    fields = obj(data)
    match kind:
        case "bvar":
            return e.BVar(natural(fields["deBruijnIndex"]))
        case "fvar":
            return e.FVar(string(fields["fvarId"]))
        case "mvar":
            return e.MVar(string(obj(fields["mvarId"])["name"]))
        case "const":
            return e.Const(string(fields["declName"]), tuple(map(level, array(fields["us"]))))
        case "sort":
            return e.Sort(level(fields["u"]))
        case "app":
            return e.App(expression(fields["fn"]), expression(fields["arg"]))
        case "lam" | "forallE":
            return (e.Lam if kind == "lam" else e.Forall)(
                string(fields["binderName"]),
                expression(fields["binderType"]),
                expression(fields["body"]),
                _BINDERS[string(fields["binderInfo"])],
            )
        case "letE":
            return e.Let(
                string(fields["declName"]),
                expression(fields["type"]),
                expression(fields["value"]),
                expression(fields["body"]),
                boolean(fields["nondep"]),
            )
        case "lit":
            tag, literal = tagged(fields)
            val = obj(literal)["val"]
            if tag == "natVal":
                return e.Lit(natural(val))
            if tag == "strVal":
                return e.Lit(string(val))
            raise ValueError(f"unknown Lean literal {tag}")
        case "mdata":
            return e.MData(tuple(map(metadata, array(fields["data"]))), expression(fields["expr"]))
        case "proj":
            return e.Proj(string(fields["typeName"]), natural(fields["idx"]), expression(fields["struct"]))
        case _:
            raise ValueError(f"unknown Lean expression {kind}")
