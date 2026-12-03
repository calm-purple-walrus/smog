import Lake
import Lake.Load.Workspace

open Lake Lean

/-- All module sources of the root package's configured libraries and executables. -/
unsafe def main (args : List String) : IO Unit := do
  let [output] := args | throw (IO.userError "expected output file")
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let (elan?, some lean, some lake) ← findInstall? | throw (IO.userError "missing Lake installation")
  let .ok env ← (Env.compute lake lean elan?).toBaseIO | throw (IO.userError "invalid Lake environment")
  let some ws ← (loadWorkspace { lakeEnv := env, wsDir := ← IO.currentDir }).toBaseIO
    | throw (IO.userError "cannot load Lake workspace")
  let mut modules := #[]
  for lib in ws.root.leanLibs do
    modules := modules ++ (← ws.runBuild lib.modules.fetch)
  for exe in ws.root.leanExes do
    modules := modules ++ (← ws.runBuild exe.root.transImports.fetch) ++ #[exe.root]
  let mut seen : NameSet := {}
  let mut result := #[]
  for m in modules do
    if m.pkg.wsIdx == ws.root.wsIdx && !seen.contains m.name then
      seen := seen.insert m.name
      result := result.push (toJson (m.name.toString, m.leanFile.toString))
  IO.FS.writeFile output (toJson result).compress
