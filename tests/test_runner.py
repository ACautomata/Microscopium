import unittest
from pathlib import Path

from tlacheck import CheckResult, CheckRunner, SpecRegistry, Verdict, check

FIXTURES = Path(__file__).parent / "fixtures"


class RecordingChecker:
    def __init__(self):
        self.calls = []

    def check(self, spec, config, options, timeout):
        self.calls.append(config.name)
        if config.name == "violation.cfg":
            raise RuntimeError("checker broke")
        return CheckResult(Verdict.PASSED)


class TestRunner(unittest.TestCase):
    def test_verify_accepts_function_or_binding(self):
        @check(spec="fixtures/Tiny.tla", config="fixtures/pass.cfg")
        def Next(): ...

        checker = RecordingChecker()
        runner = CheckRunner(checker)
        (binding,) = SpecRegistry().collect(Next)
        for target in (Next, binding):
            self.assertEqual(runner.verify(target).verdict, Verdict.PASSED)
        self.assertEqual(checker.calls, ["pass.cfg", "pass.cfg"])

    def test_invalid_bindings_never_reach_checker(self):
        checker = RecordingChecker()
        runner = CheckRunner(checker)
        for spec, config, operator, detail in [
            ("Missing.tla", "pass.cfg", "Next", "Missing.tla"),
            ("Tiny.tla", "missing.cfg", "Next", "missing.cfg"),
            ("Tiny.tla", "pass.cfg", "Nex", "Nex"),
        ]:

            @check(spec=FIXTURES / spec, config=FIXTURES / config, operator=operator)
            def step(): ...

            result = runner.verify(step)
            self.assertEqual(result.verdict, Verdict.ERROR)
            self.assertIn(detail, result.reason)
        self.assertEqual(runner.verify(check(eval("lambda: 1"))).verdict, Verdict.ERROR)
        self.assertEqual(checker.calls, [])

    def test_suite_continues_after_checker_failure_and_round_trips(self):
        @check(spec="fixtures/Tiny.tla", config="fixtures/pass.cfg")
        @check(spec="fixtures/Tiny.tla", config="fixtures/violation.cfg")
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
        @check(spec=FIXTURES / "Tiny.tla", config=FIXTURES / "pass.cfg")
        def Next(): ...

        Next.__code__ = Next.__code__.replace(co_filename="<string>")
        result = CheckRunner(RecordingChecker()).verify(Next)
        self.assertEqual(result.verdict, Verdict.ERROR)
        self.assertIn("source", result.reason)
