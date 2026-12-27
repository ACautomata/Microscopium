import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from microscopium.adapter.cli import CommandLine
from microscopium import TLA, CheckOptions, SpecBinding, SpecRegistry, check


class TestRegistry(unittest.TestCase):
    def test_conventions_preserve_function_identity(self):
        def next_step(value):
            return value + 1

        self.assertIs(check(TLA())(next_step), next_step)
        self.assertEqual(next_step(1), 2)
        specs = Path(__file__).parent / "specs"
        self.assertEqual(
            SpecRegistry().collect(next_step),
            [
                SpecBinding(
                    next_step,
                    specs / "next_step.tla",
                    specs / "next_step.cfg",
                    "next_step",
                    300,
                    CheckOptions(),
                )
            ],
        )

    def test_rediscovery_keeps_distinct_declarations_once(self):
        options = CheckOptions(workers=4, extra_args=["-gzip"])

        @check(TLA("A.tla", config="/other.cfg", operator="A"))
        @check(TLA("/B.tla"))
        @check(
            TLA("A.tla", config="/other.cfg", operator="A", options=options),
            timeout=None,
        )
        def step():
            pass

        registry = SpecRegistry()
        registry.collect(step)
        self.assertEqual(
            registry.collect(step),
            [
                SpecBinding(
                    step,
                    Path(__file__).parent / "A.tla",
                    Path("/other.cfg"),
                    "A",
                    None,
                    options,
                ),
                SpecBinding(
                    step, Path("/B.tla"), Path("/B.cfg"), "step", 300, CheckOptions()
                ),
                SpecBinding(
                    step,
                    Path(__file__).parent / "A.tla",
                    Path("/other.cfg"),
                    "A",
                    300,
                    CheckOptions(),
                ),
            ],
        )

    def test_missing_source_defers_error(self):
        def step():
            pass

        step.__code__ = step.__code__.replace(co_filename="<string>")
        (binding,) = SpecRegistry().collect(check(TLA())(step))
        self.assertIsNone(binding.spec)
        self.assertIsNone(binding.config)

    def test_class_and_module_methods(self):
        for target in (Counter, sys.modules[__name__]):
            bindings = SpecRegistry().collect(target)
            self.assertEqual(
                [b.operator for b in bindings], ["step", "reset", "create"]
            )

    def test_scan_imports_packages_and_skips_excluded_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            package = root / "countermodel"
            package.mkdir()
            (package / "__init__.py").write_text("from .steps import increment")
            (package / "steps.py").write_text(
                "from microscopium import TLA, check\n@check(TLA())\ndef increment(): pass"
            )
            (package / "unsafe.py").write_text("raise RuntimeError")
            for name in ("countermodel", "countermodel.steps"):
                self.addCleanup(sys.modules.pop, name, None)
            for target in (root, package):
                (binding,) = SpecRegistry().collect(target, exclude=["unsafe.py"])
                self.assertEqual(binding.spec, package / "specs/increment.tla")
            (binding,) = SpecRegistry().collect(
                sys.modules["countermodel"], exclude=["unsafe.py"]
            )
            self.assertEqual(binding.operator, "increment")

    def test_failed_import_restores_search_path(self):

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(sys, "path", sys.path.copy()),
        ):
            original = sys.path.copy()
            file = Path(directory) / "broken_model.py"
            file.write_text(
                "import sys\nsys.path.insert(0, 'leaked')\nraise RuntimeError"
            )
            with self.assertRaises(RuntimeError):
                SpecRegistry().collect(file)
            self.assertEqual(sys.path, original)
            with (
                patch.object(sys, "argv", ["microscopium", "list", str(file)]),
                patch.object(sys, "stderr"),
                self.assertRaises(SystemExit),
            ):
                CommandLine().execute()
            self.assertEqual(sys.path, original)


class Counter:
    @check(TLA())
    def step(self):
        pass

    @staticmethod
    @check(TLA())
    def reset():
        pass

    @classmethod
    @check(TLA())
    def create(cls):
        return cls()
