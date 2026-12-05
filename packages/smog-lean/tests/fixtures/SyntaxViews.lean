import Demo
open Probe

macro "tidyIt" : tactic => `(tactic| simp)

theorem bare (n : Nat) : ⟪n⟫ = n := by simp
theorem withArgs (n : Nat) : ⟪n⟫ = n := by simp [unwrap]
theorem restricted (n : Nat) : ⟪n⟫ = n := by simp only [unwrap]
theorem custom (n : Nat) : ⟪n⟫ = n := by tidyIt

theorem steps (n : Nat) : ⟪n⟫ = n ∧ True := by
  have h : ⟪n⟫ = n := by { simp only [unwrap] }
  constructor <;> first | exact h | trivial

theorem locations (n : Nat) (h : ⟪n⟫ = 0) : n = 0 := by
  simp only [unwrap] at h
  all_goals exact h

def terms {α : Type} [Inhabited α] (x y : α) : Nat → α :=
  fun k =>
    let next := k + 1
    have result : α := x
    match k, next with
    | 0, _ => result
    | _, _ => y

def cases : Nat → Nat := fun | 0 => 1 | n => n

def binderKinds {α : Type} ⦃β : Type⦄ [Inhabited α] [inst : Inhabited β] (x y : α) : α := x

example (n : Nat) : ⟪n⟫ = n := by simp (disch := simp only) [unwrap]
