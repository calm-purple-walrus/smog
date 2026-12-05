import Demo

namespace GuardTests

set_option pp.universes true in
#guard 1 + 1 == 2

/-- info: 3 -/
#guard_msgs in
#eval 1 + 2

#eval "#guard true"
example : True := by trivial
#guard_expr 0 = 0

-- A quotation in a macro and the command produced by its invocation.
macro "generatedGuard" : command => `(#guard true)
generatedGuard

end GuardTests
