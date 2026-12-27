from tlacheck.adapter.tlc import TlcChecker
from tlacheck.spec import (
    BindingInfo,
    Checker,
    CheckOptions,
    CheckResult,
    CheckRunner,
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
    "CheckRunner",
    "SpecBinding",
    "SpecRegistry",
    "Verdict",
    "check",
]


CheckRunner.default_checker = TlcChecker
