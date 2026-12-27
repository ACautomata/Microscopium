import hashlib
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

TLC_VERSION = "1.8.0"
TLC_URL = (
    f"https://github.com/tlaplus/tlaplus/releases/download/v{TLC_VERSION}/tla2tools.jar"
)
TLC_SHA256 = "660e7b331afbf57249801377f8352d12d953c838bf94e1dedd6b4c42bc6766c8"


@dataclass(frozen=True)
class Unavailable:
    reason: str
    verdict = "UNAVAILABLE"


class Toolchain:
    def __init__(
        self,
        *,
        jar: str | Path | None = None,
        probe: Callable[[], bool] | None = None,
        download: Callable[[str, Path], None] | None = None,
    ):
        self.jar = jar
        self.probe = probe or self._java_available
        self.download = download or self._download

    def resolve(self) -> Path | Unavailable:
        override = self.jar or os.getenv("TLACHECK_JAR")
        root = Path(os.getenv("TLACHECK_CACHE_DIR") or "~/.cache/tlacheck")
        target = Path(override) if override else root / "tla2tools.jar"
        try:
            target = target.expanduser().absolute()
            if not self.probe():
                raise OSError("Install Java and ensure java is on PATH")
            if override:
                if not target.is_file():
                    raise OSError("Configured TLC jar not found")
                return target
            return self._install(target)
        except (OSError, HTTPException, ValueError, RuntimeError) as error:
            return Unavailable(f"{error}. Download {TLC_URL} and place it at {target}.")

    def _java_available(self) -> bool:
        try:
            result = subprocess.run(
                ["java", "-version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    def _install(self, target: Path) -> Path:
        root = target.parent
        if target.is_file() and self._verified(target):
            return target
        root.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=root, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            self.download(TLC_URL, temporary)
            if not self._verified(temporary):
                raise ValueError("SHA-256 mismatch")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target

    def _verified(self, path: Path) -> bool:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == TLC_SHA256

    def _download(self, url: str, destination: Path) -> None:
        with urlopen(url, timeout=30) as response, destination.open("wb") as stream:
            shutil.copyfileobj(response, stream)
