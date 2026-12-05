universe u

namespace Probe

/-- A binary tree. -/
inductive Tree (α : Type u) where
  | leaf (value : α)
  | fork (left right : Tree α)

structure Pair where
  (x y : Nat)
  total (extra : Nat) : Nat := x + y + extra

class Pointed (α : Type u) where
  point : α

instance : Pointed Nat := ⟨0⟩
private def «a.b» : Nat := 42
opaque selected {α : Type u} [p : Pointed α] : α := p.point
abbrev Count := Nat
axiom proposition : Prop

def wrap (n : Nat) : Nat := n + 0
notation "⟪" n "⟫" => Probe.wrap n
@[simp] theorem unwrap (n : Nat) : ⟪n⟫ = n := Nat.add_zero n

end Probe
