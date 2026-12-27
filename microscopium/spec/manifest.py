import json
import re
from dataclasses import dataclass, replace

from microscopium.spec.binding import Lean
from microscopium.spec.relation import Condition, Relation
from microscopium.spec.provenance import Evidence, Provenance
from microscopium.spec.runner import CheckRunner


@dataclass
class Manifest:
    """Logical Lean module relations and independent coverage requirements."""

    relations: list[dict]
    coverage: dict

    @classmethod
    def build(
        cls,
        bindings,
        *,
        strict=False,
        required=(),
        required_functions=(),
        projects=None,
        evidence=None,
    ):
        required = set(required)
        required_functions = set(required_functions)
        runner = CheckRunner(projects=projects)
        records = Evidence({} if evidence is None else evidence).records
        by_id = {}
        for binding in bindings:
            relation, lean = binding.relation, binding.lean
            if not relation or not lean or not lean.module:
                continue
            if relation.id in by_id:
                raise ValueError(f"Duplicate relation id {relation.id!r}")
            fn = binding.function
            try:
                resolved = runner.resolve(binding)
            except (OSError, ValueError, RuntimeError):
                resolved = replace(binding, spec=None)
            by_id[relation.id] = relation.to_dict() | {
                "function": f"{fn.__module__}.{fn.__qualname__}",
                "project": lean.project,
                "module": lean.module,
                "theorem": lean.theorem,
                "implementation": Provenance.implementation(binding),
                "proof": Provenance.proof(resolved),
            }
        rows = [by_id[key] for key in sorted(by_id)]
        gaps = []
        if strict:
            for row in rows:
                if not row["proof"]["raw"]:
                    gaps.append({"reason": "unresolved_module", "id": row["id"]})
                if not row["implementation"]["ast"]:
                    gaps.append({"reason": "unresolved_function", "id": row["id"]})
                for test in row["tests"]:
                    status = records.get(test, {}).get("status", "missing")
                    if status != "passed":
                        gaps.append(
                            {"reason": "test_" + status, "id": row["id"], "test": test}
                        )
        if strict and not rows:
            gaps.append({"reason": "empty"})
        for key in sorted(required - by_id.keys()):
            gaps.append({"reason": "missing_relation", "id": key})
        for name in sorted(required_functions - {row["function"] for row in rows}):
            gaps.append({"reason": "missing_function", "function": name})
        return cls(
            rows,
            {
                "strict": strict,
                "required": sorted(required),
                "required_functions": sorted(required_functions),
                "passed": not gaps,
                "gaps": gaps,
            },
        )

    @property
    def passed(self) -> bool:
        return self.coverage["passed"]

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "relations": self.relations,
            "coverage": self.coverage,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    def diff(self, after: "Manifest") -> dict:
        """Describe relation changes without applying an approval policy."""
        old = self._index()
        new = after._index()
        changes = []
        for key in sorted(old.keys() | new.keys()):
            left, right = old.get(key), new.get(key)
            if left == right:
                continue
            if left is None:
                kinds = ["added"]
            elif right is None:
                kinds = ["removed"]
            else:
                kinds = self._changes(left, right)
            changes.append({"id": key, "kinds": kinds, "before": left, "after": right})
        return {"schema_version": 1, "changes": changes}

    @staticmethod
    def _changes(left, right):
        fields = (
            "function",
            "project",
            "module",
            "theorem",
            "property",
            "conditions",
            "mapping",
            "tests",
        )
        kinds = [
            "renamed" if field == "function" else field
            for field in fields
            if left[field] != right[field]
        ]
        before, after = left["implementation"], right["implementation"]
        if before != after:
            if not (before["ast"] and after["ast"]):
                kinds.append("implementation")
            elif before["ast"] != after["ast"]:
                kinds.append("syntax")
            else:
                kinds.append("formatting")
        if left["proof"] != right["proof"]:
            kinds.append("proof")
        return kinds

    @classmethod
    def from_json(cls, text: str) -> "Manifest":
        def unique(pairs):
            record = dict(pairs)
            if len(record) != len(pairs):
                raise ValueError("Duplicate manifest key")
            return record

        data = json.loads(text, object_pairs_hook=unique)
        if (
            not isinstance(data, dict)
            or type(data.get("schema_version")) is not int
            or data["schema_version"] != 1
            or not isinstance(data.get("relations"), list)
            or not isinstance(data.get("coverage"), dict)
            or not isinstance(data["coverage"].get("passed"), bool)
        ):
            raise ValueError("Invalid manifest or unsupported schema version")
        manifest = cls(data["relations"], data["coverage"])
        manifest._index()
        return manifest

    def _index(self):
        rows = {}
        for row in self.relations:
            try:
                if not isinstance(row["conditions"], list):
                    raise ValueError("Invalid manifest conditions")
                relation = Relation(
                    row["id"],
                    row["property"],
                    [Condition(**item) for item in row["conditions"]],
                    row["mapping"],
                    row["tests"],
                )
                expected = relation.to_dict().keys() | {
                    "project",
                    "module",
                    "theorem",
                    "function",
                    "implementation",
                    "proof",
                }
                if row.keys() != expected:
                    raise ValueError("Unexpected manifest relation fields")
                Lean(
                    project=row["project"], module=row["module"], theorem=row["theorem"]
                )
                if not isinstance(row["function"], str) or not row["function"].strip():
                    raise ValueError("Invalid manifest function")
                self._digest(row["implementation"], ("raw", "ast"))
                self._digest(row["proof"], ("raw",))
            except (TypeError, KeyError) as error:
                raise ValueError("Invalid manifest relation") from error
            if relation.id in rows:
                raise ValueError(f"Duplicate relation id {relation.id!r}")
            rows[relation.id] = row
        return rows

    @staticmethod
    def _digest(record, fields):
        if record["algorithm"] != "sha256" or record.keys() != {"algorithm", *fields}:
            raise ValueError("Unsupported manifest digest algorithm")
        for field in fields:
            value = record[field]
            if value is not None and not re.fullmatch("[0-9a-f]{64}", value):
                raise ValueError("Invalid manifest digest")
