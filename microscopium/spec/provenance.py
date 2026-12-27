import ast
import hashlib
import inspect
import json
import subprocess
import textwrap
import tomllib
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from microscopium.spec.binding import SpecBinding


@dataclass(frozen=True)
class Evidence:
    records: dict[str, dict]

    @classmethod
    def from_json(cls, text: str) -> dict[str, dict]:
        return cls.parse(text).records

    @classmethod
    def parse(cls, text: str) -> "Evidence":
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError(f"Duplicate evidence key {key!r}")
                result[key] = value
            return result

        return cls(json.loads(text, object_pairs_hook=unique))

    def __post_init__(self):
        if not isinstance(self.records, dict):
            raise ValueError("Expected evidence keyed by test identifier")
        for key, record in self.records.items():
            if (
                not isinstance(key, str)
                or not key.strip()
                or not isinstance(record, dict)
                or record.get("status")
                not in ("passed", "failed", "skipped", "missing")
                or not isinstance(record.get("reason", ""), str)
            ):
                raise ValueError(f"Invalid test evidence for {key!r}")

    def select(self, binding: SpecBinding) -> dict:
        missing = {"status": "missing", "reason": "No test evidence supplied"}
        return (
            {
                key: dict(self.records.get(key, missing))
                for key in binding.relation.tests
            }
            if binding.relation
            else {}
        )


@dataclass(frozen=True)
class Provenance:
    binding: SpecBinding

    def git_sha(self) -> str | None:
        try:
            source = inspect.getsourcefile(self.binding.function)
            if source and Path(source).is_file():
                return subprocess.check_output(
                    ["git", "rev-parse", "--verify", "HEAD"],
                    cwd=Path(source).parent,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=3,
                ).strip()
        except (OSError, TypeError, ValueError, subprocess.SubprocessError):
            pass
        return None

    @staticmethod
    def version() -> str | None:
        project = Path(__file__).resolve().parents[2] / "pyproject.toml"
        if project.is_file():
            try:
                declared = tomllib.loads(project.read_text())["project"]
                if declared["name"] == "microscopium":
                    return declared["version"]
            except (OSError, ValueError, KeyError, TypeError):
                pass
        try:
            return metadata.version("microscopium")
        except metadata.PackageNotFoundError:
            return None

    @staticmethod
    def implementation(binding: SpecBinding) -> dict:
        digest = {"algorithm": "sha256", "raw": None, "ast": None}
        try:
            source = inspect.getsource(binding.function)
            digest["raw"] = hashlib.sha256(source.encode()).hexdigest()
            node = ast.parse(textwrap.dedent(source)).body[0]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                node.decorator_list = [
                    decorator
                    for decorator in node.decorator_list
                    if not (
                        isinstance(decorator, ast.Call)
                        and ast.unparse(decorator.func)
                        in ("check", "microscopium.check")
                    )
                ]
                digest["ast"] = hashlib.sha256(ast.dump(node).encode()).hexdigest()
        except (OSError, TypeError, SyntaxError, ValueError, IndexError):
            pass
        return digest

    @staticmethod
    def proof(binding: SpecBinding) -> dict:
        raw = None
        if binding.spec:
            try:
                raw = hashlib.sha256(binding.spec.read_bytes()).hexdigest()
            except OSError:
                pass
        return {"algorithm": "sha256", "raw": raw}

    def mathlib_version(self) -> str | None:
        root = self.binding.resolved_root
        if not root:
            return None
        try:
            manifest = json.loads((root / "lake-manifest.json").read_text())
            if isinstance(manifest, dict):
                for package in manifest.get("packages", []):
                    if isinstance(package, dict) and package.get("name") == "mathlib":
                        rev = package.get("rev")
                        return rev if isinstance(rev, str) and rev else None
        except (OSError, ValueError, TypeError):
            pass
        return None
