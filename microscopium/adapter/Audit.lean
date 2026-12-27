import Lean
open Lean

def elaborate (file : String) (setup? : Option ModuleSetup) :
    IO (Environment × Array (Name × ConstantInfo) × Bool) := do
  -- Keep the recovered environment to validate the target even after tactic errors.
  let inputCtx := Parser.mkInputContext (← IO.FS.readFile file) file
  let opts := Elab.async.set {} true
  let snap ← Language.Lean.process (fun header => do
    if let some cfg := setup? then
      liftM <| cfg.dynlibs.forM Lean.loadDynlib
      return .ok {
        package? := cfg.package?
        mainModuleName := cfg.name
        isModule := cfg.isModule || header.isModule
        imports := cfg.imports?.getD header.imports
        plugins := cfg.plugins
        importArts := cfg.importArts
        opts := opts.mergeBy (fun _ _ value => value) cfg.options.toOptions
      }
    return .ok { mainModuleName := `Main, imports := header.imports,
                 isModule := header.isModule, opts }) none {inputCtx with }
  let errors ← (Language.toSnapshotTree snap).runAndReport opts true {}
  let some state := Language.Lean.waitForFinalCmdState? snap | throw (IO.userError "No command state")
  let env := state.env
  let decls := env.constants.foldStage2 (fun acc n c => acc.push (n,c)) #[]
  return (env, decls, errors)

def compiled (cfg : ModuleSetup) :
    IO (Environment × Array (Name × ConstantInfo) × Bool) := do
  cfg.dynlibs.forM Lean.loadDynlib
  let env ← importModules #[{module := cfg.name, importAll := true}] {}
    (plugins := cfg.plugins) (loadExts := true) (arts := cfg.importArts)
  let some idx := env.getModuleIdx? cfg.name | throw (IO.userError "Missing module")
  let decls := env.header.moduleData[idx.toNat]!.constants.map fun c => (c.name, c)
  return (env, decls, false)

unsafe def main (args : List String) : IO UInt32 := do
  enableInitializersExecution
  let file :: report :: setup :: targets := args | return 2
  let setup? ← if setup.isEmpty then pure none else some <$> ModuleSetup.load ⟨setup⟩
  let (env, decls, errors) ← match setup? with
    | some cfg => if cfg.importArts.contains cfg.name then compiled cfg else elaborate file setup?
    | none => elaborate file none
  let decls := match targets with
    | [] => decls
    | [target] => decls.filter fun (n, _) => n.toString == target
    | _ => #[]
  let ctx : Core.Context := { fileName := file, fileMap := default }
  let _ ← (show CoreM Unit from do
    let mut axioms : NameSet := {}
    for (n, _) in decls do
      for ax in ← collectAxioms n do
        axioms := axioms.insert ax
    let result := Json.mkObj [
      ("theorems", toJson (decls.filter fun (n, c) =>
        (c matches .thmInfo _) && declRangeExt.contains env n).size),
      ("axioms", toJson (axioms.toList.map Name.toString))]
    IO.FS.writeFile report result.compress
    ).toIO ctx {env}
  return if errors then 10 else 0
