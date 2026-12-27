import re
from pathlib import Path


class TlaPreflight:
    def validate(self, spec: Path, config: Path, operator: str) -> str | None:
        for path in (spec, config):
            if not path.is_file():
                return f"Missing file {path}"
        try:
            source = spec.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            return f"{spec}: {error}"
        definition = rf"^\s*{re.escape(operator)}\s*(?:\([^)]*\)\s*)?=="
        if not re.search(definition, self._code(source), re.MULTILINE):
            return f"Operator {operator} missing from {spec}"
        return None

    def _code(self, source: str) -> str:
        # Inside a block only nested delimiters have meaning.
        tokens = re.compile(r'\\\*.*|"(?:\\.|[^"\\\n])*"|\(\*')
        delimiters = re.compile(r"\(\*|\*\)")
        parts = []
        depth = position = 0
        while match := (delimiters if depth else tokens).search(source, position):
            if not depth:
                parts.append(source[position : match.start()])
                parts.append(" " if not match[0].startswith('"') else match[0])
            if match[0] == "(*":
                depth += 1
            elif match[0] == "*)":
                depth -= 1
            position = match.end()
        if not depth:
            parts.append(source[position:])
        return "".join(parts)
