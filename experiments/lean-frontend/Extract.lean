import Lean

open Lean Elab

deriving instance ToJson for LevelMVarId, Level, BinderInfo, Literal
private def metadataValue : DataValue → Json
  | .ofString s => Json.mkObj [("string", toJson s)]
  | .ofName n => Json.mkObj [("name", toJson n)]
  | .ofNat n => Json.mkObj [("nat", toJson n)]
  | .ofInt i => Json.mkObj [("int", toJson i)]
  | .ofBool b => Json.mkObj [("bool", toJson b)]
  | .ofSyntax s => Json.mkObj [("syntax", toJson (reprStr s))]
instance : ToJson MData := ⟨fun m => toJson (m.entries.map fun (k, v) => (k, metadataValue v))⟩
deriving instance ToJson for MVarId, Expr

private def offsets (s : Syntax) : Json :=
  match s.getPos?, s.getTailPos? with
  | some a, some b => toJson #[a.byteIdx, b.byteIdx]
  | _, _ => Json.null

private partial def written (s : Syntax) : Json :=
  let form := match s with
    | .ident .. => "ident"
    | .atom .. => "atom"
    | .node .. => "node"
    | .missing => "missing"
  let token := match s with
    | .ident _ raw .. => toJson raw.toString
    | .atom _ val => toJson val
    | _ => Json.null
  Json.mkObj [
    ("token", token),
    ("form", toJson form), ("kind", toJson s.getKind.toString),
    ("span", offsets s), ("children", .arr (s.getArgs.map written))]

-- A narrow probe of identifier occurrences whose elaborated term is a constant.
private partial def references (env : Environment) (tree : InfoTree) (acc : Array Json) : Array Json :=
  match tree with
  | .context _ t => references env t acc
  | .hole _ => acc
  | .node info children =>
    let acc := Id.run do
      let .ofTermInfo t := info | return acc
      let .ident (.original ..) .. := t.stx | return acc
      let .const target _ := t.expr.consumeMData | return acc
      let owner := (env.header.moduleNames[·]!) <$> env.getModuleIdxFor? target
      return acc.push (Json.mkObj [
        ("span", offsets t.stx), ("target", toJson target.toString),
        ("module", toJson (owner.getD env.mainModule).toString)])
    children.foldl (fun a t => references env t a) acc

private def declarations (env : Environment) (fm : FileMap) (expressions : Bool) : Array Json := Id.run do
  let mut result := #[]
  for (name, c) in env.constants.map₂ do
    let some ranges := declRangeExt.find? env name | continue
    let kind := match c with
      | .thmInfo _ => "theorem"
      | .defnInfo _ => "definition"
      | _ => "other"
    let span := fun (r : DeclarationRange) =>
      toJson #[(fm.ofPosition r.pos).byteIdx, (fm.ofPosition r.endPos).byteIdx]
    let constants := fun (e : Expr) => e.getUsedConstants.map (·.toString)
    let terms := if expressions && kind == "theorem" then
      [("typeExpr", toJson c.type), ("bodyExpr", toJson (c.value? true))]
    else []
    result := result.push (Json.mkObj (terms ++ [
      ("name", toJson name.toString), ("kind", toJson kind),
      ("span", span ranges.range), ("selection", span ranges.selectionRange),
      ("typeConstants", toJson (constants c.type)),
      ("valueConstants", toJson ((c.value? true).map constants))]))
  return result

unsafe def main (args : List String) : IO Unit := do
  let (mod, output, expressions) ← match args with
    | [mod, output] => pure (mod, output, false)
    | [mod, output, "--expressions"] => pure (mod, output, true)
    | _ => throw (IO.userError "expected module, output path and optional --expressions")
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let file := mod ++ ".lean"
  let ctx := Parser.mkInputContext (← IO.FS.readFile file) file
  let (header, parser, messages) ← Parser.parseHeader ctx
  let (env, messages) ← processHeader header {} messages ctx (mainModule := mod.toName)
  if messages.hasErrors then
    for msg in messages.toList do
      IO.eprintln (← msg.toString)
    throw (IO.userError "import failed")
  let state := Command.mkState env messages {}
  let state := { state with infoState.enabled := true }
  let result ← Elab.IO.processCommands ctx parser state
  let finalState := result.commandState
  if finalState.messages.hasErrors then
    for msg in finalState.messages.toList do
      IO.eprintln (← msg.toString)
    throw (IO.userError "elaboration failed")
  let refs := finalState.infoState.trees.foldl (fun a t => references finalState.env t a) #[]
  let data := Json.mkObj [
    ("schema", toJson 1), ("module", toJson finalState.env.mainModule.toString),
    ("header", written header.raw), ("commands", .arr (result.commands.map written)),
    ("references", .arr refs), ("declarations", .arr (declarations finalState.env ctx.fileMap expressions))]
  IO.FS.writeFile output data.compress
