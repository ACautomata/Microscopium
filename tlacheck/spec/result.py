import json
from dataclasses import asdict, dataclass
from enum import StrEnum

from tlacheck.spec.binding import CheckOptions, SpecBinding


class Verdict(StrEnum):
    PASSED = "PASSED"
    VIOLATED = "VIOLATED"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class CheckResult:
    verdict: Verdict
    reason: str | None = None
    raw_output: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> "CheckResult":
        return cls.from_dict(json.loads(text))

    @classmethod
    def from_dict(cls, data: dict) -> "CheckResult":
        return cls(**{**data, "verdict": Verdict(data["verdict"])})


@dataclass(frozen=True)
class BindingInfo:
    """Serializable binding identity without importing code on deserialization."""

    module: str
    function: str
    spec: str | None
    config: str | None
    operator: str
    timeout: float | None
    options: CheckOptions

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def capture(cls, binding: SpecBinding) -> "BindingInfo":
        return cls(
            binding.function.__module__,
            binding.function.__qualname__,
            str(binding.spec) if binding.spec else None,
            str(binding.config) if binding.config else None,
            binding.operator,
            binding.timeout,
            binding.options,
        )


@dataclass(frozen=True)
class SuiteResult:
    entries: list[tuple[BindingInfo, CheckResult]]

    def to_json(self) -> str:
        return json.dumps(
            {
                "entries": [
                    {"binding": info.to_dict(), "result": asdict(result)}
                    for info, result in self.entries
                ]
            }
        )

    @classmethod
    def from_json(cls, text: str) -> "SuiteResult":
        entries = []
        for item in json.loads(text)["entries"]:
            binding = item["binding"]
            binding["options"] = CheckOptions(**binding["options"])
            entries.append(
                (BindingInfo(**binding), CheckResult.from_dict(item["result"]))
            )
        return cls(entries)
