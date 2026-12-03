"""Run only on the trusted fixture. Lean can execute code during elaboration."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def walk(node):
    yield node
    for child in node["children"]:
        yield from walk(child)


def source_text(source, span):
    a, b = span
    assert 0 <= a <= b <= len(source)
    source[:a].decode()
    return source[a:b].decode()


def place(source, offset):
    prefix = source[:offset].decode()
    return prefix.count("\n") + 1, len(prefix.rsplit("\n", 1)[-1]) + 1


def extract(module):
    output = ROOT / ".lake" / f"{module}.json"
    subprocess.run(["lake", "env", "lean", "--run", "Extract.lean", module, output], cwd=ROOT, check=True)
    data = json.loads(output.read_bytes())
    assert (data["schema"], data["module"]) == (1, module)
    source = (ROOT / f"{module}.lean").read_bytes()
    nodes = [n for root in [data["header"], *data["commands"]] for n in walk(root)]
    for n in nodes:
        if n["span"] is not None:
            text = source_text(source, n["span"])
            if n["token"] is not None:
                assert text == n["token"], (text, n)
        else:
            assert n["token"] is None
    print(module, len(nodes), "nodes,", sum(n["span"] is None for n in nodes), "without spans")
    return data, source, nodes


def check():
    subprocess.run(["lake", "build"], cwd=ROOT, check=True)
    base, base_source, base_nodes = extract("Base")
    client, source, nodes = extract("Client")
    assert source_text(source, client["header"]["span"]) == "import Base"

    # The notation works both later in its defining file and after import.
    (local,) = [n for n in base_nodes if n["span"] and source_text(base_source, n["span"]) == "⟪n⟫"]
    uses = [n for n in nodes if n["kind"] == local["kind"]]
    assert len(uses) == 2
    for n in uses:
        assert source_text(source, n["span"]) == "⟪α⟫"
        assert [c["token"] for c in n["children"]] == ["⟪", "α", "⟫"]
    assert [place(source, p) for p in uses[0]["span"]] == [(6, 35), (6, 38)]
    print("Notation", local["kind"], uses[0]["span"])

    # Three generated definitions share the notation command's range.
    generated = [d for d in base["declarations"] if source_text(base_source, d["span"]).startswith("notation ")]
    assert len(generated) == 3
    assert all(d["kind"] == "definition" and d["span"] == generated[0]["span"] for d in generated)
    print("Generated names", [d["name"] for d in generated])

    decls = {d["name"]: d for d in client["declarations"]}
    for name, tactic, body in [
        ("explicitProof", "exact", "exact /- 🦉 -/ unwrap α"),
        ("implicitProof", "simp", "simp"),
    ]:
        d = decls["Examples." + name]
        assert d["kind"] == "theorem"
        assert source_text(source, d["selection"]) == name
        assert source_text(source, d["span"]) == f"theorem {name} (α : Nat) : ⟪α⟫ = α := by\n  {body}"
        (step,) = [n for n in nodes if n["kind"] == "Lean.Parser.Tactic." + tactic]
        assert source_text(source, step["span"]) == body
        assert "Probe.wrap" in d["typeConstants"]
        assert "Probe.unwrap" in d["valueConstants"]
        print(name, "proof constants", d["valueConstants"])

    refs = client["references"]
    (ref,) = [r for r in refs if r["target"] == "Probe.unwrap"]
    assert ref["module"] == "Base"
    assert source_text(source, ref["span"]) == "unwrap"
    assert [place(source, p) for p in ref["span"]] == [(7, 17), (7, 23)]
    (target,) = [d for d in base["declarations"] if d["name"] == ref["target"]]
    assert target["kind"] == "theorem"
    assert source_text(base_source, target["selection"]) == "unwrap"
    assert any(r["span"] == decls["Examples.explicitProof"]["selection"] for r in refs)
    assert len(refs) > len({(tuple(r["span"]), r["target"], r["module"]) for r in refs})
    print("Explicit reference", ref)
    print("All checks passed.")


if __name__ == "__main__":
    check()
