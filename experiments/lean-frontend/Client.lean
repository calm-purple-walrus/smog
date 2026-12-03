import Base

open Probe
namespace Examples

theorem explicitProof (α : Nat) : ⟪α⟫ = α := by
  exact /- 🦉 -/ unwrap α

theorem implicitProof (α : Nat) : ⟪α⟫ = α := by
  simp

end Examples
