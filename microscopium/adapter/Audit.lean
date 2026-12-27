import Lean
open Lean

unsafe def main (args : List String) : IO UInt32 := do
  enableInitializersExecution
  let file :: report :: setup :: targets := args | return 2
  let setup? ← if setup.isEmpty then pure none else some <$> ModuleSetup.load ⟨setup⟩
  let some env ← Elab.runFrontend (← IO.FS.readFile file) {} file `Main
      (jsonOutput := true) (setup? := setup?) | return 10
  let decls := env.constants.foldStage2 (fun acc n c => acc.push (n,c)) #[]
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
      ("theorems", toJson (decls.filter (·.2.isTheorem)).size),
      ("axioms", toJson (axioms.toList.map Name.toString))]
    IO.FS.writeFile report result.compress
    ).toIO ctx {env}
  return 0
