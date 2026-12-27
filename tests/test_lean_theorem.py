import shutil
import tempfile
import unittest
from pathlib import Path

from microscopium import CheckRunner, Lean, SpecRegistry, Verdict, check


@unittest.skipUnless(shutil.which("lean"), "Lean not installed")
class TestLeanTheorem(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "Example.lean"
        self.source.with_name("lean-toolchain").write_text("leanprover/lean4:v4.37.1")
        self.runner = CheckRunner()

    def verify(self, theorem, trusted_axioms=()):
        @check(Lean(self.source, theorem=theorem, trusted_axioms=trusted_axioms))
        def example(): ...

        (binding,) = SpecRegistry().collect(example)
        return self.runner.verify(binding)

    def test_only_target_dependencies_are_audited(self):
        self.source.write_text(
            "theorem A.ok : True := trivial\n"
            "example : True := sorry\n"
            "theorem unfinished : True := sorry\n"
            "theorem B.ok : True := unfinished"
        )
        result = self.verify("A.ok")
        self.assertEqual(result.verdict, Verdict.PASSED, result)
        self.assertEqual(result.axioms, [])
        result = self.verify("B.ok")
        self.assertEqual(result.verdict, Verdict.UNPROVEN, result)
        self.assertEqual(result.untrusted_axioms, ["sorryAx"])

    def test_trust_is_local_to_each_binding(self):
        self.source.write_text(
            "axiom A.assumption1 : True\ntheorem ok : True := A.assumption1"
        )

        for trusted, verdict, unknown in [
            (("A.assumption1",), Verdict.PASSED, []),
            ((), Verdict.UNPROVEN, ["A.assumption1"]),
        ]:
            result = self.verify("ok", trusted)
            self.assertEqual(result.verdict, verdict, result)
            self.assertEqual(result.axioms, ["A.assumption1"])
            self.assertEqual(result.untrusted_axioms, unknown)

    def test_sorry_cannot_be_trusted_even_for_complete_proofs(self):
        self.source.write_text("theorem ok : True := trivial")
        self.assertEqual(self.verify("ok", ("sorryAx",)).verdict, Verdict.ERROR)

    def test_target_must_be_a_fully_qualified_local_theorem(self):
        self.source.write_text(
            "def proof : True := trivial\ntheorem A.ok : True := proof"
        )
        for target in ["ok", "proof", "True.intro", "Nat.add_comm", "missing", ""]:
            with self.subTest(target=target):
                self.assertEqual(self.verify(target).verdict, Verdict.ERROR)

    def test_compilation_errors_anywhere_block_the_target(self):
        self.source.write_text(
            "theorem ok : True := trivial\ndef invalid : Nat := true"
        )
        self.assertEqual(self.verify("ok").verdict, Verdict.ERROR)

    def test_missing_target_takes_precedence_over_unsolved_goals(self):
        self.source.write_text("theorem t : True ∧ True := by constructor")
        self.assertEqual(self.verify("missing").verdict, Verdict.ERROR)
        self.assertEqual(self.verify("t").verdict, Verdict.UNPROVEN)
