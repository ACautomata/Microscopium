from tlacheck.adapter.cache import FileCache
from tlacheck.adapter.discovery import ModuleDiscovery
from tlacheck.adapter.preflight import TlaPreflight
from tlacheck.adapter.tlc import TlcChecker
from tlacheck.spec import (
    BindingInfo,
    Checker,
    CheckOptions,
    CheckResult,
    CheckRunner,
    CounterexampleTrace,
    SpecBinding,
    SpecRegistry,
    SuiteResult,
    Verdict,
    check,
)

__all__ = [
    "BindingInfo",
    "SuiteResult",
    "Checker",
    "CheckOptions",
    "CheckResult",
    "CounterexampleTrace",
    "CheckRunner",
    "SpecBinding",
    "SpecRegistry",
    "Verdict",
    "check",
]


CheckRunner.default_checker = TlcChecker
CheckRunner.default_cache = FileCache

CheckRunner.default_preflight = TlaPreflight
SpecRegistry.discovery = ModuleDiscovery()
