import Lean
import Lean.Server.References
import Lean.Util.PtrSet

open Lean Elab

deriving instance ToJson for BinderInfo, Literal
private def metadataValue : DataValue → Json
  | .ofString s => Json.mkObj [("string", toJson s)]
  | .ofName n => Json.mkObj [("name", toJson n)]
  | .ofNat n => Json.mkObj [("nat", toJson n)]
  | .ofInt i => Json.mkObj [("int", toJson i)]
  | .ofBool b => Json.mkObj [("bool", toJson b)]
  | .ofSyntax s => Json.mkObj [("syntax", toJson (reprStr s))]
instance : ToJson MData := ⟨fun m => toJson (m.entries.map fun (k, v) => (k, metadataValue v))⟩

/-- Each row contains a constructor tag, its scalar fields, and indices of its children.
The last row is the root. Use an explicit postorder stack and retain Lean's pointer sharing. -/
private unsafe def nodeTable {α : Type} (root : α) (describe : α → Array Json × List α) : Json := Id.run do
  let mut ids : PtrMap α Nat := mkPtrMap
  let mut rows : Array Json := #[]
  let mut pending := [(root, false)]
  while let (node, ready) :: rest := pending do
    pending := rest
    if ids.contains node then continue
    let (fields, children) := describe node
    if !ready && !children.isEmpty then
      pending := children.foldr (fun child tail => (child, false) :: tail) ((node, true) :: pending)
    else
      let row := children.foldl (fun row child => row.push (toJson (ids.find? child).get!)) fields
      ids := ids.insert node rows.size
      rows := rows.push (.arr row)
  return .arr rows

private unsafe def levelTable (root : Level) : Json := nodeTable root fun
  | .zero => (#["zero"], [])
  | .succ u => (#["succ"], [u])
  | .max u v => (#["max"], [u, v])
  | .imax u v => (#["imax"], [u, v])
  | .param n => (#["param", toJson n], [])
  | .mvar m => (#["mvar", toJson m.name], [])

private unsafe def expressionTable (root : Expr) : Json := nodeTable root fun
  | .bvar i => (#["bvar", toJson i], [])
  | .fvar f => (#["fvar", toJson f.name], [])
  | .mvar m => (#["mvar", toJson m.name], [])
  | .sort u => (#["sort", levelTable u], [])
  | .const n us => (#["const", toJson n, toJson (us.map levelTable)], [])
  | .app f a => (#["app"], [f, a])
  | .lam n t b bi => (#["lam", toJson n, toJson bi], [t, b])
  | .forallE n t b bi => (#["forallE", toJson n, toJson bi], [t, b])
  | .letE n t v b nondep => (#["letE", toJson n, toJson nondep], [t, v, b])
  | .lit l => (#["lit", toJson l], [])
  | .mdata d b => (#["mdata", toJson d], [b])
  | .proj n i s => (#["proj", toJson n, toJson i], [s])

private def rangeJson (fm : FileMap) (r : Syntax.Range) : Json :=
  let place := fun p => let pos := fm.toPosition p; #[pos.line, pos.column + 1]
  toJson #[place r.start, place r.stop]

private def span (fm : FileMap) (s : Syntax) : Json :=
  (s.getRange?.map (rangeJson fm)).getD Json.null

private def writtenImports (fm : FileMap) (header : HeaderSyntax) : IO (Array Json) := do
  let `(Parser.Module.header| $[module]? $[prelude]? $imports*) := header
    | throw (IO.userError "unexpected module header syntax")
  imports.mapM fun stx => do
    let `(Parser.Module.import| $[public%$pub]? $[meta%$metaTk]? import $[all%$allTk]? $mod) := stx
      | throw (IO.userError s!"unexpected import at {span fm stx}")
    return Json.mkObj [("module", toJson mod.getId.toString), ("span", span fm stx),
      ("public", toJson pub.isSome), ("meta", toJson metaTk.isSome), ("all", toJson allTk.isSome)]

/-- Use the language server's resolution and its distinction between definitions and uses.
Keep original identifier occurrences and emit them in source order. -/
private def writtenReferences (fm : FileMap) (trees : Array InfoTree) : Array Json := Id.run do
  let refs := Server.findModuleRefs fm trees (localVars := false) (allowSimultaneousBinderUse := true)
  let mut found : Array (Lsp.Range × Json) := #[]
  for (ident, info) in refs do
    let .const mod decl := ident | continue
    let target := (privateToUserName decl.toName).toString
    for use in info.usages do
      let stx := use.stx
      -- Lean also records .some as a dotIdent and the field in p.point as a wrapped identifier.
      unless stx.isIdent || stx.isOfKind ``Parser.Term.dotIdent ||
          (stx.isOfKind Parser.Term.identProjKind && stx[0].isIdent) do continue
      if info.definition.any (·.range == use.range) then continue
      let some r := stx.getRange? | continue
      found := found.push (use.range, Json.mkObj [
        ("span", rangeJson fm r), ("target", toJson target), ("module", toJson mod)])
  return (found.qsort (·.1 < ·.1)).map Prod.snd

/-- Ordinary comments live in the parser's leading and trailing whitespace. Doc comments
are syntax of their own. Keep the entire doc as one range, including for Verso docs. -/
private partial def comments (ctx : Parser.InputContext) (env : Environment)
    (roots : Array Syntax) : Array Json := Id.run do
  let initial := Parser.mkParserState ctx.inputString
  let tokens := Parser.getTokenTable env
  let consume := fun (fn : Parser.ParserFn) pos =>
    (fn.run ctx { env, options := {} } tokens (initial.setPos pos)).pos
  let record := fun kind start stop => Json.mkObj [("kind", toJson (kind : String)),
    ("span", rangeJson ctx.fileMap ⟨start, stop⟩)]
  -- Overlapping source info can refer to the same trivia. Key by position for uniqueness and order.
  let trivia := fun (part : Substring.Raw) (found : Std.TreeMap Nat Json) => Id.run do
    let mut found := found
    let mut pos := part.startPos
    while pos < part.stopPos do
      let ch := ctx.get pos
      let next := ctx.next pos
      if ch.isWhitespace then
        pos := next
      else if ctx.get next == '-' && (ch == '-' || ch == '/') then
        let line := ch == '-'
        let parser := if line then Parser.takeUntilFn (· == '\n')
          else Parser.finishCommentBlock (pushMissingOnError := false) 1
        let stop := consume parser (ctx.next next)
        if stop > part.stopPos then break
        found := found.insert pos.byteIdx (record (if line then "line" else "block") pos stop)
        pos := stop
      else break
    return found
  let rec visit (found : Std.TreeMap Nat Json) (s : Syntax) := Id.run do
    if s.isOfKind ``Parser.Command.docComment || s.isOfKind ``Parser.Command.moduleDoc then
      if let .original leading start .. := s.getHeadInfo then
        if let .original _ _ trailing stop := s.getTailInfo then
          let kind := if s.isOfKind ``Parser.Command.moduleDoc then "module_doc" else "declaration_doc"
          return trivia trailing ((trivia leading found).insert start.byteIdx (record kind start stop))
    let mut found := found
    if let some (.original leading _ trailing _) := s.getInfo? then
      found := trivia trailing (trivia leading found)
    return s.getArgs.foldl visit found
  return (roots.foldl visit {}).valuesArray

/-- Number the original parser objects with children before parents. A declaration's fragments
are objects from these same trees, even when several wrappers have identical source ranges. -/
private unsafe def indexSyntax (fm : FileMap) (s : Syntax) :
    StateM (Array Json × PtrMap Syntax Nat) Nat := do
  if let some i := (← get).2.find? s then return i
  let children ← s.getArgs.mapM (indexSyntax fm)
  let (form, spelling) : String × Option String := match s with
    | .node .. => ("node", none)
    | .ident _ raw .. => ("ident", some raw.toString)
    | .atom _ val => ("atom", some val)
    | .missing => ("missing", none)
  let record := Json.mkObj [("form", toJson form), ("kind", toJson s.getKind.toString),
    ("span", span fm s), ("token", toJson spelling), ("children", toJson children)]
  let (records, ids) ← get
  let i := records.size
  set (records.push record, ids.insert s i)
  return i

private def child (s : Syntax) (kind : Name) : Syntax :=
  (s.getArgs.find? (·.isOfKind kind)).getD .missing

private partial def nodes (s : Syntax) (p : Syntax → Bool) : Array Syntax :=
  if p s then #[s] else if s.isQuot then #[] else s.getArgs.flatMap (nodes · p)

private def namesIn (s : Syntax) : Array Syntax :=
  nodes s (fun n => n.isIdent || n.isOfKind ``Parser.Term.hole)

private def token (s : Syntax) : String :=
  if s.isIdent then s.getId.toString else s.getAtomVal

private def binder (fm : FileMap) (s : Syntax) : Json := Id.run do
  let (kind, names) := match s.getKind with
    | ``Parser.Term.explicitBinder => ("explicit", namesIn s[1])
    | ``Parser.Term.implicitBinder => ("implicit", namesIn s[1])
    | ``Parser.Term.strictImplicitBinder => ("strict implicit", namesIn s[1])
    | ``Parser.Term.instBinder => ("instance implicit", namesIn s[1])
    | _ => ("explicit", #[s])
  return Json.mkObj [("kind", toJson kind), ("names", toJson (names.map fun n =>
    if n.isIdent then n.getId.toString else "_")), ("span", span fm s)]

private structure Reader where
  env : Environment
  fm : FileMap
  bodies : Bool
  encodeExpr : Expr → Json
  syntaxId : Syntax → IO (Option Nat)
  /-- Several constants can have the same written name location. -/
  atName : Std.HashMap Nat (Array ConstantInfo)

private def reader (env : Environment) (fm : FileMap) (bodies : Bool) (encodeExpr : Expr → Json)
    (syntaxId : Syntax → IO (Option Nat)) : Reader := Id.run do
  let mut atName := {}
  for (n, c) in env.constants.map₂ do
    if let some ranges := declRangeExt.find? env n then
      let pos := (fm.ofPosition ranges.selectionRange.pos).byteIdx
      atName := atName.alter pos fun cs => some ((cs.getD #[]).push c)
  return {env, fm, bodies, encodeExpr, syntaxId, atName}

private def Reader.record (r : Reader) (c : ConstantInfo) (kind : String)
    (source name mods sig body : Syntax) (members : Array Json := #[]) : IO Json := do
  let n := privateToUserName c.name
  let typeSpec := (nodes sig[1] (·.isOfKind ``Parser.Term.typeSpec))[0]?.getD .missing
  let vis := (nodes mods (fun s => s.isOfKind ``Parser.Command.private ||
    s.isOfKind ``Parser.Command.public))[0]?.map (fun s => s[0].getAtomVal)
  let attrs := nodes mods (·.isOfKind ``Parser.Term.attrInstance)
  let attributes := attrs.map fun a =>
    let head := (nodes a[1] (fun s => s.isAtom || s.isIdent))[0]?.getD .missing
    Json.mkObj [("name", toJson (token head)), ("span", span r.fm a)]
  let doc := (nodes mods (·.isOfKind ``Parser.Command.docComment))[0]?.map
    (fun s => (TSyntax.mk (ks := ``Parser.Command.docComment) s).getDocString)
  let facts := match c with
    | .inductInfo i => [("parameters", toJson i.numParams), ("indices", toJson i.numIndices),
                        ("recursive", toJson i.isRec)]
    | .ctorInfo i => [("fieldCount", toJson i.numFields)]
    | _ => []
  return Json.mkObj (facts ++ [
    ("kind", toJson kind), ("name", toJson (Name.mkSimple n.getString!).toString),
    ("within", toJson (if n.getPrefix.isAnonymous then "" else n.getPrefix.toString)),
    ("span", span r.fm source), ("nameSpan", span r.fm name),
    ("writtenType", toJson (← r.syntaxId typeSpec[1])), ("writtenBody", toJson (← r.syntaxId body)),
    ("binders", toJson (sig[0].getArgs.map (binder r.fm))),
    ("attributes", toJson attributes), ("visibility", toJson (vis.getD "default")),
    ("protected", toJson (!(nodes mods (·.isOfKind ``Parser.Command.protected)).isEmpty)),
    ("doc", toJson (doc.getD "")), ("members", toJson members),
    ("type", r.encodeExpr c.type), ("body", if r.bodies then toJson ((c.value? true).map r.encodeExpr) else Json.null)])

private def Reader.candidates (r : Reader) (s : Syntax) : Array ConstantInfo :=
  (s.getPos?.bind fun p => r.atName[p.byteIdx]?).getD #[]

private def signature (s : Syntax) : Syntax :=
  (s.getArgs.find? fun a => a.isOfKind ``Parser.Command.declSig ||
    a.isOfKind ``Parser.Command.optDeclSig).getD .missing

private def Reader.members (r : Reader) (decl : Syntax) (owner : Name) : IO (Array Json) := do
  let mut result := #[]
  for ctor in nodes decl (·.isOfKind ``Parser.Command.ctor) do
    let name := ctor[3]
    for c in r.candidates name do
      if let .ctorInfo v := c then
        if v.induct == owner then
          result := result.push (← r.record c "constructor" ctor name ctor[2] (signature ctor) .missing)
  for fields in nodes decl (·.isOfKind ``Parser.Command.structFields) do
    for field in fields[0].getArgs do
      for id in field.getArgs.flatMap (fun n =>
        if n.isIdent then #[n] else if n.isOfKind nullKind then n.getArgs.filter (·.isIdent) else #[]) do
        if let some info := getFieldInfo? r.env owner id.getId then
          if let some c := r.env.find? info.projFn then
            let defaultVal := (field.getArgs.flatMap (fun n => n.getArgs)).find?
              (·.isOfKind ``Parser.Term.binderDefault)
            result := result.push (← r.record c "field" field id field[0] (signature field)
              ((defaultVal.getD .missing)[1]))
  return result

private def matchesKind (kind : String) (c : ConstantInfo) : Bool :=
  match kind, c with
  | "inductive", .inductInfo _ | "structure", .inductInfo _ | "class", .inductInfo _
  | "axiom", .axiomInfo _ | "theorem", .thmInfo _ | "opaque", .opaqueInfo _
  | "instance", .defnInfo _ | "instance", .thmInfo _
  | "def", .defnInfo _ | "def", .opaqueInfo _ | "abbrev", .defnInfo _ => true
  | _, _ => false

private def Reader.item (r : Reader) (cmd : Syntax) (inGuardMsgs : Bool) : IO (Option Json) := do
  let decl := cmd[1]
  let kind := if decl[0].isOfKind ``Parser.Command.classTk then "class"
    else if decl[0].isOfKind ``Parser.Command.structureTk then "structure"
    else if decl.isOfKind ``Parser.Command.instance then "instance" else decl[0].getAtomVal
  if !["def","abbrev","opaque","theorem","axiom","instance","inductive","structure","class"].contains kind then
    return none
  let id := if kind == "instance" then decl[3][0][0] else (child decl ``Parser.Command.declId)[0]
  let selection := if id.isMissing then decl[1] else id
  let candidates := (r.candidates selection).filter fun c => matchesKind kind c &&
    (id.isMissing || (privateToUserName c.name).getString! == id.getId.getString!)
  -- An expected error inside #guard_msgs can leave a written declaration without a constant.
  if inGuardMsgs && candidates.isEmpty then return none
  let #[c] := candidates | throw (IO.userError s!"expected one {kind} at {span r.fm selection}, found {candidates.size}")
  let parts := decl.getArgs.flatMap fun a => if a.isOfKind nullKind then a.getArgs else #[a]
  let body := (parts.find? fun a => [``Parser.Command.declValSimple,
    ``Parser.Command.declValEqns, ``Parser.Command.whereStructInst].contains a.getKind).getD .missing
  let body := if body.isOfKind ``Parser.Command.declValSimple then body[1] else body
  let members ← match c with
    | .inductInfo _ => r.members decl c.name
    | _ => pure #[]
  return some (← r.record c kind cmd id cmd[0] (signature decl) body members)

private structure WrittenCommands where
  items : Array Json := #[]
  tests : Array Json := #[]

private partial def Reader.collectCommands (r : Reader) (s : Syntax) (inGuardMsgs := false) :
    StateT WrittenCommands IO Unit := do
  if s.isQuot || s.isOfKind ``Parser.Command.docComment || s.isOfKind ``Parser.Command.moduleDoc then return
  if s.isOfKind ``Parser.Command.declaration then
    if let some item ← r.item s inGuardMsgs then
      modify fun out => { out with items := out.items.push item }
    return
  let guardMsgs := s.isOfKind ``Lean.guardMsgsCmd
  if guardMsgs || s.isOfKind ``Parser.Command.guardCmd then
    let keyword := if guardMsgs then s[1] else s[0]
    let test := Json.mkObj [("kind", toJson keyword.getAtomVal), ("keywordSpan", span r.fm keyword),
      ("span", span r.fm s)]
    modify fun out => { out with tests := out.tests.push test }
  for child in s.getArgs do
    r.collectCommands child (inGuardMsgs || guardMsgs)

private def checkMessages (messages : MessageLog) : IO Unit := do
  if messages.hasErrors then
    for msg in messages.toList do IO.eprintln (← msg.toString)
    throw (IO.userError "Lean elaboration failed")

private def lintSetting? (fm : FileMap) (options : OptionDecls) (s : Syntax)
    (scope : Syntax.Range) (kind : String) : Option Json := do
  let name := s[1].getId
  guard (Name.isPrefixOf `linter name)
  let .ofBool _ := (← options.find? name).defValue | none
  let val := s[3].getAtomVal
  guard (val == "true" || val == "false")
  let directive := ⟨← s[0].getPos?, ← s[3].getTailPos?⟩
  pure <| Json.mkObj [("option", toJson name.toString), ("value", toJson (val == "true")),
    ("span", rangeJson fm directive), ("scope", rangeJson fm scope), ("scopeKind", toJson kind)]

private partial def collectLintSettings (fm : FileMap) (options : OptionDecls) (s : Syntax)
    (stop : String.Pos.Raw) (scopeKind : String) : StateM (Array Json) Unit := do
  if s.isQuot || s.isOfKind ``Parser.Command.docComment || s.isOfKind ``Parser.Command.moduleDoc then return
  let add := fun directive scope kind => do
    if let some record := lintSetting? fm options directive scope kind then modify (·.push record)
  if s.isOfKind ``Parser.Command.«in» then
    let some body := s[2].getRange? | return
    if s[0].isOfKind ``Parser.Command.set_option then
      add s[0] body "command"
    else
      collectLintSettings fm options s[0] body.stop "command"
    collectLintSettings fm options s[2] body.stop "command"
  else if s.isOfKind ``Parser.Term.set_option || s.isOfKind ``Parser.Tactic.set_option then
    let some body := s[5].getRange? | return
    let kind := if s.isOfKind ``Parser.Term.set_option then "term" else "tactic"
    add s body kind
    collectLintSettings fm options s[5] body.stop kind
  else if s.isOfKind ``Parser.Command.set_option then
    if let some start := s.getTailPos? then add s ⟨start, stop⟩ scopeKind
  else
    for child in s.getArgs do collectLintSettings fm options child stop scopeKind

/-- Lean's command snapshots carry the actual scope depth after elaboration, including scopes
opened or closed by macros. The next command at a shallower depth ends a standalone setting. -/
private def writtenLintSettings (ctx : Parser.InputContext) (options : OptionDecls)
    (first : Language.Lean.CommandParsedSnapshot) : Array Json := Id.run do
  let mut snap := first
  let mut commands := []
  repeat
    commands := (snap.stx, snap.elabSnap.resultSnap.get.cmdState.scopes.length) :: commands
    let some next := snap.nextCmdSnap? | break
    snap := next.task.get
  let mut later : List (Nat × String.Pos.Raw) := []
  let mut settings := []
  for (cmd, depth) in commands do
    later := later.dropWhile (·.1 >= depth)
    let stop := later.head?.map Prod.snd |>.getD ctx.endPos
    let kind := if depth > 1 then "section" else "file"
    let (_, found) := (collectLintSettings ctx.fileMap options cmd stop kind).run #[]
    if !found.isEmpty then settings := found :: settings
    if let some start := cmd.getPos? then later := (depth, start) :: later
  return settings.toArray.flatten

unsafe def main (args : List String) : IO Unit := do
  let [file, setupFile, output, bodies] := args | throw (IO.userError "expected source, setup, output, bodies")
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let setup ← ModuleSetup.load setupFile
  setup.dynlibs.forM loadDynlib
  let ctx := Parser.mkInputContext (← IO.FS.readFile file) file
  let (header, parser, messages) ← Parser.parseHeader ctx
  let header : HeaderSyntax := header
  let opts := setup.options.toOptions
  let (env, messages) ← processHeaderCore header.startPos (setup.imports?.getD header.imports)
    (setup.isModule || header.isModule) opts messages ctx (plugins := setup.plugins)
    (mainModule := setup.name) (package? := setup.package?) (arts := setup.importArts) (headerStx? := header)
  checkMessages messages
  let initial := Command.mkState env messages opts
  let state ← Elab.IO.processCommandsIncrementally ctx parser { initial with infoState.enabled := true } none
  checkMessages state.commandState.messages
  let commands := state.commands.filter fun cmd => !cmd.isOfKind ``Parser.Command.eoi
  let (headerId, table) := indexSyntax ctx.fileMap header.raw |>.run (#[], mkPtrMap)
  let (commandIds, (syntaxNodes, ids)) := (commands.mapM (indexSyntax ctx.fileMap)).run table
  let r := reader state.commandState.env ctx.fileMap (bodies == "true") expressionTable fun s => do
    if s.isMissing then return none
    let some i := ids.find? s | throw (IO.userError s!"missing parser node for {s.getKind}")
    return some i
  let (_, written) ← (commands.forM (r.collectCommands ·)).run {}
  IO.FS.writeFile output (Json.mkObj [("schema", toJson 8), ("module", toJson setup.name),
    ("lintSettings", toJson (writtenLintSettings ctx (← getOptionDecls) state.initialSnap)),
    ("imports", toJson (← writtenImports ctx.fileMap header)),
    ("references", toJson (writtenReferences ctx.fileMap state.commandState.infoState.trees.toArray)),
    ("syntax", toJson syntaxNodes), ("header", toJson headerId), ("commands", toJson commandIds),
    ("comments", toJson (comments ctx state.commandState.env (#[header.raw] ++ state.commands))),
    ("items", toJson written.items), ("tests", toJson written.tests)]).compress
