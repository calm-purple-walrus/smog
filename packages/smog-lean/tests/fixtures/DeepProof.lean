import Lean

set_option maxRecDepth 10000

theorem keepTrue (p : True) : True := p
theorem keepBoth (p _q : True) : True := p

elab "deepProof" : term => do
  let mut proof := Lean.mkConst ``True.intro
  for _ in [:1200] do
    proof := Lean.mkApp (Lean.mkConst ``keepTrue) proof
  return Lean.mkApp2 (Lean.mkConst ``keepBoth) proof proof

theorem deep : True := deepProof
