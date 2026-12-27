from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from types import MappingProxyType


@dataclass(frozen=True)
class Condition:
    """A labelled premise. Its expression is opaque text."""

    kind: str
    expression: str


@dataclass(frozen=True)
class Relation:
    """Stable identity and applicability of one function-to-spec binding."""

    id: str
    property: str
    conditions: tuple[Condition, ...] = ()
    mapping: Mapping[str, str] = field(default_factory=dict)
    tests: tuple[str, ...] = ()

    def __post_init__(self):
        self._text("id", self.id)
        self._text("property", self.property)
        if not isinstance(self.conditions, (tuple, list)):
            raise ValueError(f"Relation {self.id}: expected a list of conditions")
        for index, condition in enumerate(self.conditions):
            name = f"conditions[{index}]"
            if not isinstance(condition, Condition):
                raise ValueError(f"Relation {self.id}: expected Condition at {name}")
            self._text(f"{name}.kind", condition.kind)
            self._text(f"{name}.expression", condition.expression)
        if not isinstance(self.mapping, Mapping):
            raise ValueError(f"Relation {self.id}: expected a mapping")
        for key, value in self.mapping.items():
            self._text("mapping key", key)
            self._text(f"mapping[{key!r}]", value)
        if not isinstance(self.tests, (tuple, list)):
            raise ValueError(f"Relation {self.id}: expected a list of tests")
        for index, test in enumerate(self.tests):
            self._text(f"tests[{index}]", test)
        if len(set(self.tests)) != len(self.tests):
            raise ValueError(f"Relation {self.id}: duplicate tests")
        object.__setattr__(self, "conditions", tuple(self.conditions))
        mapping = MappingProxyType(dict(sorted(self.mapping.items())))
        object.__setattr__(self, "mapping", mapping)
        object.__setattr__(self, "tests", tuple(sorted(self.tests)))

    def _text(self, name: str, value: str):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Relation {self.id!r}: invalid {name} {value!r}")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "property": self.property,
            "conditions": [asdict(item) for item in self.conditions],
            "mapping": dict(self.mapping),
            "tests": list(self.tests),
        }
