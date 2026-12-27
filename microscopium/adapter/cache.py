import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from microscopium.adapter.toolchain import TLC_VERSION
from microscopium.spec.binding import CheckOptions
from microscopium.spec.result import CheckResult


class FileCache:
    """Content-addressed TLC results. Checker identity takes precedence over fallback jar settings."""

    def __init__(self, root: Path | None = None, *, jar: Path | str | None = None):
        self.root = root
        self.jar = jar

    def key(
        self,
        spec: Path,
        config: Path,
        options: CheckOptions,
        *,
        identity: str | None = None,
    ) -> str:
        inputs = [
            self._digest(spec),
            self._digest(config),
            asdict(options),
            TLC_VERSION,
        ]
        override = self.jar or os.getenv("TLACHECK_JAR")
        if identity is not None:
            inputs.append(identity)
        elif override:
            inputs.append(self._digest(Path(override).expanduser()))
        return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

    def _digest(self, path: Path) -> str:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def _entry(self, key: str) -> Path:
        root = self.root or Path(os.getenv("TLACHECK_CACHE_DIR") or "~/.cache/tlacheck")
        return root.expanduser() / "results" / f"{key}.json"

    def read(self, key: str) -> CheckResult | None:
        try:
            data = json.loads(self._entry(key).read_text(encoding="utf-8"))
            payload = data["result"]
            if hashlib.sha256((key + payload).encode()).hexdigest() == data["checksum"]:
                return CheckResult.from_json(payload)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
        ):
            pass
        return None

    def write(self, key: str, result: CheckResult) -> None:
        entry = self._entry(key)
        entry.parent.mkdir(parents=True, exist_ok=True)
        payload = result.to_json()
        checksum = hashlib.sha256((key + payload).encode()).hexdigest()
        stream = NamedTemporaryFile(
            dir=entry.parent, delete=False, mode="w", encoding="utf-8"
        )
        temporary = Path(stream.name)
        try:
            with stream:
                json.dump({"checksum": checksum, "result": payload}, stream)
            temporary.replace(entry)
        finally:
            temporary.unlink(missing_ok=True)
