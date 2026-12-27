from types import FunctionType, ModuleType
from typing import Protocol

from microscopium.spec.binding import SpecBinding
from microscopium.spec.result import SuiteResult
from microscopium.spec.runner import Checker, CheckRunner, ResultCache


class Discovery(Protocol):
    def discover(self, target, exclude) -> list: ...


class SpecRegistry:
    discovery: Discovery

    def __init__(
        self, checker: Checker | None = None, *, cache: ResultCache | None = None
    ):
        self.runner = CheckRunner(checker, cache=cache)
        self._bindings = {}
        self._relations: dict[str, SpecBinding] = {}

    def run_all(
        self, *, timeout: float | None = None, force: bool = False
    ) -> SuiteResult:
        return self.runner.verify_all(self.bindings, timeout=timeout, force=force)

    @property
    def bindings(self) -> list[SpecBinding]:
        return list(self._bindings.values())

    def collect(self, target, exclude=()) -> list[SpecBinding]:
        """Collect in declaration order. Only scan directories safe to import.

        Exclusion globs match relative paths or individual path components.
        """
        for item in self.discovery.discover(target, exclude):
            self._visit(item)
        return self.bindings

    def collect_module(self, module: ModuleType) -> list[SpecBinding]:
        """Inspect only this module, even if it is a package initializer."""
        self._visit(module)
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
        for binding in getattr(target, "__microscopium__", ()):
            if binding.relation is not None:
                key = binding.relation.id
                previous = self._relations.setdefault(key, binding)
                if previous is not binding:
                    first, second = previous.function, binding.function
                    raise ValueError(
                        f"Duplicate relation id {key!r} on "
                        f"{first.__module__}.{first.__qualname__} and "
                        f"{second.__module__}.{second.__qualname__}"
                    )
            self._bindings.setdefault(id(binding), binding)
