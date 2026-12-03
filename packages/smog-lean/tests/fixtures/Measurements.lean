import Demo
/-! Module documentation. -/

/-- Two lines of
    declaration documentation. -/
theorem short
    (n : Nat)
    : n = n := by rfl -- a one-line proof

theorem steps : True := by
  /- outer comment
     /- nested -/ -/
  skip -- inline comment

  trivial

axiom fact : True
def literal := r#"first

-- literal text
last"#
def another := /- inline -/ 1
