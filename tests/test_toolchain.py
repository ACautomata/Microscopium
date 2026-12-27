import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from microscopium.adapter.toolchain import Toolchain


class TestToolchain(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory())) / "cache"
        self.enterContext(
            patch.dict(os.environ, {"TLACHECK_CACHE_DIR": str(self.cache)}, clear=True)
        )
        self.download = Mock(side_effect=AssertionError("unexpected download"))
        self.tools = Toolchain(probe=lambda: True, download=self.download)

    def test_explicit_jar_takes_precedence_over_environment(self):
        local = self.cache.parent / "local.jar"
        local.write_bytes(b"custom jar")
        os.environ["TLACHECK_JAR"] = str(local)
        self.assertEqual(self.tools.resolve(), local)
        other = self.cache.parent / "other.jar"
        other.write_bytes(b"other build")
        explicit = Toolchain(jar=other, probe=lambda: True, download=self.download)
        self.assertEqual(explicit.resolve(), other)
        self.assertFalse(self.cache.exists())

    def test_verified_download_is_published_once_and_reused(self):
        target = self.cache / "tla2tools.jar"

        def download(url, destination):
            self.assertEqual(
                url,
                "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar",
            )
            destination.write_bytes(b"abc")
            self.assertFalse(target.exists())

        self.download.side_effect = download
        with patch(
            "microscopium.adapter.toolchain.TLC_SHA256",
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        ):
            self.assertEqual(self.tools.resolve(), target)
            self.assertEqual(target.read_bytes(), b"abc")
            self.assertEqual(self.tools.resolve(), target)
        self.download.assert_called_once()

    def test_rejected_download_never_replaces_existing_bytes(self):
        self.cache.mkdir()
        target = self.cache / "tla2tools.jar"
        target.write_bytes(b"corrupt")
        self.download.side_effect = lambda url, destination: destination.write_bytes(
            b"bad"
        )
        failure = self.tools.resolve()
        self.assertEqual(failure.verdict, "UNAVAILABLE")
        self.assertIn("SHA-256", failure.reason)
        self.assertIn(str(target), failure.reason)
        self.assertIn(
            "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar",
            failure.reason,
        )
        self.assertEqual(list(self.cache.iterdir()), [target])
        self.assertEqual(target.read_bytes(), b"corrupt")

    def test_network_failure_reports_manual_installation(self):
        self.download.side_effect = OSError("offline")
        result = self.tools.resolve()
        self.assertEqual(result.verdict, "UNAVAILABLE")
        self.assertIn("offline", result.reason)
        self.assertIn(str(self.cache / "tla2tools.jar"), result.reason)
        self.assertIn(
            "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar",
            result.reason,
        )
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_missing_java_reports_default_location_without_downloading(self):
        del os.environ["TLACHECK_CACHE_DIR"]
        os.environ["HOME"] = str(self.cache.parent)
        result = Toolchain(probe=lambda: False, download=self.download).resolve()
        self.assertEqual(result.verdict, "UNAVAILABLE")
        self.assertIn("Java", result.reason)
        self.assertIn(
            str(self.cache.parent / ".cache/tlacheck/tla2tools.jar"), result.reason
        )
        self.assertIn(
            "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar",
            result.reason,
        )

    def test_missing_override_does_not_trigger_download(self):
        missing = self.cache.parent / "missing.jar"
        os.environ["TLACHECK_JAR"] = str(missing)
        result = self.tools.resolve()
        self.assertEqual(result.verdict, "UNAVAILABLE")
        self.assertIn(str(missing), result.reason)

    def test_relative_cache_remains_usable_when_tlc_changes_directory(self):
        os.environ["TLACHECK_CACHE_DIR"] = os.path.relpath(self.cache)
        self.download.side_effect = lambda url, destination: destination.write_bytes(
            b"abc"
        )
        with patch(
            "microscopium.adapter.toolchain.TLC_SHA256",
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        ):
            self.assertTrue(self.tools.resolve().is_absolute())
