namespace Probe

def wrap (n : Nat) : Nat := n + 0

notation "⟪" n "⟫" => Probe.wrap n

@[simp] theorem unwrap (n : Nat) : ⟪n⟫ = n := Nat.add_zero n

end Probe
