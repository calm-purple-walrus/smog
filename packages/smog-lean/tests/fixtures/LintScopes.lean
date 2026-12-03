import Demo

set_option linter.all false
def before := 0

namespace Outer.Inner
set_option linter.unusedVariables false
#guard_msgs in
def quiet (x : Nat) := 0

section Local
set_option linter.unusedVariables true
/-- Variable name `x` is not explicitly referenced. -/
#guard_msgs (substring := true) in
def loud (x : Nat) := 0

set_option linter.unusedVariables false in
#guard_msgs in
def once (x : Nat) := 0
def afterOnce := 0
end Local

def restored := 0
end Outer.Inner

def afterNamespace := 0
set_option linter.unusedVariables false
def disabled := 0
set_option linter.unusedVariables true
def enabled := 0

def termLocal := set_option linter.unusedVariables false in (0 : Nat)
theorem tacticLocal : True := by
  set_option linter.unusedVariables false in
    skip
  trivial

set_option pp.universes true
def text := "set_option linter.unusedVariables false"
macro "silenceUnused" : command => `(set_option linter.unusedVariables false)
