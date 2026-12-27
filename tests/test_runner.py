import unittest
from unittest.mock import patch
from pathlib import Path

from microscopium import (
    CheckOptions,
    CheckResult,
    CheckRunner,
    CounterexampleTrace,
    SpecRegistry,
    SuiteResult,
    Lean,
    Verdict,
    TLA,
    check,
)

FIXTURES = Path(__file__).parent / "fixtures"


class RecordingChecker:
    def __init__(self):
        self.calls = []
        self.parameters = []

    def check(self, spec, config, options, timeout):
        self.parameters.append((options, timeout))
        self.calls.append(config.name)
        if config.name == "violation.cfg":
            raise RuntimeError("checker broke")
        return CheckResult(Verdict.PASSED)


class Model:
    def check(self, spec, config, options, timeout):
        return CheckResult(Verdict.VIOLATED, trace=CounterexampleTrace([{"x": "1"}]))


class Proof:
    def check(self, binding, timeout):
        return CheckResult(
            Verdict.UNPROVEN,
            raw_output="warning: sorry",
            lean_version="4.37.1",
            axioms=["Example.assumption", "sorryAx"],
            untrusted_axioms=["sorryAx"],
        )


class TestRunner(unittest.TestCase):
    def test_verify_rejects_an_unbound_function(self):
        def unbound(): ...

        with self.assertRaisesRegex(ValueError, "unbound.*no.*bindings"):
            CheckRunner().verify(unbound)

    def test_call_timeout_caps_the_binding_without_changing_options(self):
        options = CheckOptions(
            workers=4, check_deadlock=False, depth=5, extra_args=["-gzip"]
        )
        for limit, cap, expected in [
            (30, 10, 10),
            (30, 40, 30),
            (30, None, 30),
            (None, 10, 10),
            (None, None, None),
            (30, 0, 0),
        ]:

            @check(
                TLA("fixtures/Tiny.tla", config="fixtures/pass.cfg", options=options),
                timeout=limit,
            )
            def Next(): ...

            checker = RecordingChecker()
            CheckRunner(checker).verify(Next, timeout=cap)
            self.assertEqual(checker.parameters, [(options, expected)])

    def test_suite_caps_each_binding_independently(self):
        @check(TLA("fixtures/Tiny.tla", config="fixtures/pass.cfg"), timeout=3)
        @check(TLA("fixtures/Tiny.tla", config="fixtures/violation.cfg"), timeout=None)
        def Next(): ...

        checker = RecordingChecker()
        registry = SpecRegistry(checker)
        registry.collect(Next)
        registry.run_all(timeout=10)
        self.assertEqual(
            checker.parameters, [(CheckOptions(), 10), (CheckOptions(), 3)]
        )

    def test_verify_accepts_function_or_binding(self):
        @check(TLA("fixtures/Tiny.tla", config="fixtures/pass.cfg"))
        def Next(): ...

        checker = RecordingChecker()
        runner = CheckRunner(checker)
        (binding,) = SpecRegistry().collect(Next)
        [(info, result)] = runner.verify(Next).entries
        self.assertEqual(info.function, Next.__qualname__)
        self.assertEqual(result.verdict, Verdict.PASSED)
        self.assertEqual(runner.verify(binding), result)
        self.assertEqual(checker.calls, ["pass.cfg", "pass.cfg"])

    def test_function_continues_after_failed_proof(self):
        @check(TLA("fixtures/Tiny.tla", config="fixtures/pass.cfg"))
        @check(Lean("missing.lean"))
        def Next(): ...

        suite = CheckRunner(RecordingChecker()).verify(Next)
        self.assertEqual(
            [(info.language, result.verdict) for info, result in suite.entries],
            [("lean", Verdict.ERROR), ("tla", Verdict.PASSED)],
        )
        self.assertEqual(SuiteResult.from_json(suite.to_json()), suite)

    def test_mixed_evidence_round_trips_with_its_targets(self):
        @check(
            Lean(
                "A.lean", theorem="Example.step", trusted_axioms=("Example.assumption",)
            )
        )
        @check(TLA("fixtures/Tiny.tla", config="fixtures/pass.cfg"))
        def Next(): ...

        with patch.object(CheckRunner, "default_proof_checker", Proof):
            suite = CheckRunner(Model()).verify(Next)
        loaded = SuiteResult.from_json(suite.to_json())
        self.assertEqual(loaded, suite)
        (model, violation), (proof, audit) = loaded.entries
        self.assertEqual(model.operator, "Next")
        self.assertEqual(violation.trace.states, [{"x": "1"}])
        self.assertEqual(proof.module, __name__)
        self.assertEqual(proof.function, Next.__qualname__)
        self.assertEqual(proof.theorem, "Example.step")
        self.assertEqual(proof.trusted_axioms, ("Example.assumption",))
        self.assertEqual(audit.untrusted_axioms, ["sorryAx"])
        self.assertIn("warning", audit.raw_output)

    def test_invalid_bindings_never_reach_checker(self):
        checker = RecordingChecker()
        runner = CheckRunner(checker)
        for spec, config, operator, detail in [
            ("Missing.tla", "pass.cfg", "Next", "Missing.tla"),
            ("Tiny.tla", "missing.cfg", "Next", "missing.cfg"),
            ("Tiny.tla", "pass.cfg", "Nex", "Nex"),
        ]:

            @check(TLA(FIXTURES / spec, config=FIXTURES / config, operator=operator))
            def step(): ...

            [(_, result)] = runner.verify(step).entries
            self.assertEqual(result.verdict, Verdict.ERROR)
            self.assertIn(detail, result.reason)
        self.assertEqual(
            runner.verify(check(TLA())(eval("lambda: 1"))).entries[0][1].verdict,
            Verdict.ERROR,
        )
        self.assertEqual(checker.calls, [])

    def test_suite_continues_after_checker_failure_and_round_trips(self):
        @check(TLA("fixtures/Tiny.tla", config="fixtures/pass.cfg"))
        @check(TLA("fixtures/Tiny.tla", config="fixtures/violation.cfg"))
        def Next(): ...

        checker = RecordingChecker()
        registry = SpecRegistry(checker)
        registry.collect(Next)
        suite = registry.run_all()
        self.assertEqual(checker.calls, ["violation.cfg", "pass.cfg"])
        first, second = suite.entries
        self.assertEqual(first[0].operator, "Next")
        self.assertEqual(first[1].verdict, Verdict.ERROR)
        self.assertIn("checker broke", first[1].reason)
        self.assertEqual(second[1].verdict, Verdict.PASSED)
        self.assertEqual(type(suite).from_json(suite.to_json()), suite)
        self.assertEqual(CheckResult.from_json(first[1].to_json()), first[1])

    def test_unknown_source_is_an_error_even_with_explicit_paths(self):
        @check(TLA(FIXTURES / "Tiny.tla", config=FIXTURES / "pass.cfg"))
        def Next(): ...

        Next.__code__ = Next.__code__.replace(co_filename="<string>")
        [(_, result)] = CheckRunner(RecordingChecker()).verify(Next).entries
        self.assertEqual(result.verdict, Verdict.ERROR)
        self.assertIn("source", result.reason)
