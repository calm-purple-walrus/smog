import Demo

open Probe

theorem explicitProof (n : Nat) : ⟪n⟫ = n := by exact unwrap n
theorem implicitProof (n : Nat) : ⟪n⟫ = n := by simp
theorem indirectProof (n : Nat) : ⟪n⟫ = n := implicitProof n

axiom typeOnly : unwrap 0 = unwrap 0
def valueOnly := unwrap 0
