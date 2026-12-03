"""Compare the domain's view of two elaborated proofs with Lean's own dependency traversal."""

import json
import subprocess

from check import ROOT, place

from smog.domain.paths import CodebasePath
from smog_lean.domain import expressions as e
from smog_lean.domain.lean import Theorem
from smog_lean.domain.places import Place, Span


def level(node):
    match node:
        case "zero":
            return e.Zero()
        case {"succ": previous}:
            return e.Succ(level(previous))
    raise AssertionError(f"unexpected universe level in the fixture: {node}")


def term(node):
    """Read the constructors exercised by Client.lean from the experimental Lean JSON."""
    match node:
        case {"bvar": {"deBruijnIndex": index}}:
            return e.BVar(index)
        case {"const": {"declName": name, "us": levels}}:
            return e.Const(name, tuple(map(level, levels)))
        case {"sort": {"u": universe}}:
            return e.Sort(level(universe))
        case {"app": {"fn": function, "arg": arg}}:
            return e.App(term(function), term(arg))
        case {"lam": {"binderInfo": "default", "binderName": name, "binderType": t, "body": body}}:
            return e.Lam(name, term(t), term(body))
        case {"forallE": {"binderInfo": "default", "binderName": name, "binderType": t, "body": body}}:
            return e.Forall(name, term(t), term(body))
    raise AssertionError(f"unexpected expression in the fixture: {node}")


def check():
    subprocess.run(["lake", "build"], cwd=ROOT, check=True)
    output = ROOT / ".lake/terms.json"
    subprocess.run(
        ["lake", "env", "lean", "--run", "Extract.lean", "Client", output, "--expressions"], cwd=ROOT, check=True
    )
    source = (ROOT / "Client.lean").read_bytes()
    file = CodebasePath("Client.lean")

    def span(offsets):
        start, end = (Place(file, *place(source, offset)) for offset in offsets)
        return Span(start, end)

    declarations = json.loads(output.read_bytes())["declarations"]
    assert {d["name"] for d in declarations} == {"Examples.explicitProof", "Examples.implicitProof"}
    for d in declarations:
        namespace, _, name = d["name"].rpartition(".")
        theorem = Theorem(
            within=namespace,
            name=name,
            module="Client",
            span=span(d["span"]),
            name_span=span(d["selection"]),
            elaborated_type=term(d["typeExpr"]),
            elaborated_body=term(d["bodyExpr"]),
        )
        assert isinstance(theorem.elaborated_type, e.Forall)
        assert isinstance(theorem.elaborated_body, e.Lam)
        types = theorem.elaborated_type.used_constants()
        proofs = theorem.elaborated_body.used_constants()
        assert types == set(d["typeConstants"])
        assert proofs == set(d["valueConstants"])
        assert "Probe.wrap" in types
        assert "Probe.unwrap" in proofs
        assert "Probe.unwrap" not in types
        print(f"{theorem.path}: type mentions Probe.wrap, proof uses Probe.unwrap ({len(proofs)} direct constants)")


if __name__ == "__main__":
    check()
