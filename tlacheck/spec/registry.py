import sys
from fnmatch import fnmatch
from importlib import import_module
from pathlib import Path
from types import FunctionType, ModuleType

from tlacheck.spec.binding import SpecBinding
from tlacheck.spec.result import BindingInfo, SuiteResult
from tlacheck.spec.runner import Checker, CheckRunner, ResultCache


class SpecRegistry:
    def __init__(
        self, checker: Checker | None = None, *, cache: ResultCache | None = None
    ):
        self.runner = CheckRunner(checker, cache=cache)
        self._bindings = {}

    def run_all(
        self, *, timeout: float | None = None, force: bool = False
    ) -> SuiteResult:
        return SuiteResult(
            [
                (
                    BindingInfo.capture(binding),
                    self.runner.verify(binding, timeout=timeout, force=force),
                )
                for binding in self.bindings
            ]
        )

    @property
    def bindings(self) -> list[SpecBinding]:
        return list(self._bindings.values())

    def collect(self, target, exclude=()) -> list[SpecBinding]:
        """Collect in declaration order. Only scan directories safe to import.

        Exclusion globs match relative paths or individual path components.
        """
        if isinstance(target, (str, Path)):
            path = Path(target)
            if isinstance(target, str) and not path.exists():
                target = import_module(target)
                if hasattr(target, "__path__"):
                    for directory in target.__path__:
                        self._scan(Path(directory).resolve(), exclude)
                    return self.bindings
            else:
                self._scan(path.resolve(), exclude)
                return self.bindings
        self._visit(target)
        return self.bindings

    def _visit(self, target):
        if isinstance(target, ModuleType):
            for member in vars(target).values():
                if (
                    isinstance(member, (FunctionType, type))
                    and member.__module__ == target.__name__
                ):
                    self._visit(member)
            return
        if isinstance(target, type):
            for member in vars(target).values():
                if isinstance(member, (staticmethod, classmethod)):
                    member = member.__func__
                if isinstance(member, FunctionType):
                    self._visit(member)
            return
        for binding in getattr(target, "__tlacheck__", ()):
            key = binding.spec, binding.config, binding.operator
            self._bindings.setdefault(key, binding)

    def _scan(self, root: Path, exclude):
        base = root if root.is_dir() else root.parent
        while (base / "__init__.py").is_file() and base != base.parent:
            base = base.parent
        sys.path.insert(0, str(base))
        try:
            files = [root] if root.is_file() else sorted(root.rglob("*.py"))
            for file in files:
                relative = file.relative_to(root) if root.is_dir() else Path(file.name)
                if any(
                    fnmatch(name, pattern)
                    for pattern in exclude
                    for name in (relative.as_posix(), *relative.parts)
                ):
                    continue
                parts = file.relative_to(base).with_suffix("").parts
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                module = import_module(".".join(parts))
                if Path(module.__file__).resolve() != file:
                    raise ImportError(
                        f"Module {module.__name__} already loaded from another path"
                    )
                self._visit(module)
        finally:
            sys.path.remove(str(base))
