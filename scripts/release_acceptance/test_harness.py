"""Narrow safety checks for the standalone acceptance tooling (stdlib only)."""

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import provision_parser
from fixtures import NOTE, PDF_LINES, text_pdf


class ProvisionSafety(unittest.TestCase):
    def test_existing_cache_is_never_modified(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "existing"
            target.mkdir()
            sentinel = target / "keep"
            sentinel.write_text("operator-owned")
            with self.assertRaises(FileExistsError):
                provision_parser.provision(target, Path(directory) / "receipt")
            self.assertEqual(sentinel.read_text(), "operator-owned")

    def test_truncated_download_removes_only_new_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "new"
            receipt = Path(directory) / "receipt"
            sibling = Path(directory) / "keep"
            sibling.write_text("preserved")
            asset = {
                "path": "model.bin",
                "url": "https://example.invalid/model",
                "size": 575283366,
                "sha256": "0" * 64,
            }
            manifest = json.dumps({"total_bytes": 575283366, "assets": [asset]})
            with (
                patch.object(Path, "read_text", return_value=manifest),
                patch.object(
                    provision_parser.urllib.request, "urlopen", return_value=io.BytesIO(b"short")
                ),
                self.assertRaises(AssertionError),
            ):
                provision_parser.provision(target, receipt)
            self.assertFalse(target.exists())
            self.assertFalse(receipt.exists())
            self.assertEqual(sibling.read_text(), "preserved")

    def test_manifest_traversal_is_rejected_before_download(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "new"
            asset = {
                "path": "../escape",
                "url": "https://example.invalid/model",
                "size": 575283366,
            }
            with (
                patch.object(
                    Path,
                    "read_text",
                    return_value=json.dumps({"total_bytes": 575283366, "assets": [asset]}),
                ),
                patch.object(provision_parser.urllib.request, "urlopen") as download,
            ):
                with self.assertRaises(AssertionError):
                    provision_parser.provision(target, Path(directory) / "receipt")
                download.assert_not_called()
            self.assertFalse((Path(directory) / "escape").exists())


class Fixtures(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler is optional for fixture validation")
    def test_pdf_is_text_native_and_fixtures_trigger_real_summary_path(self):
        # The unchanged app skips summaries below 300 chars. Ensure acceptance
        # content actually exercises generation and does not pass via that shortcut.
        self.assertGreaterEqual(len(NOTE), 300)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.pdf"
            path.write_bytes(text_pdf())
            output = subprocess.check_output(["pdftotext", str(path), "-"], text=True, timeout=5)
        self.assertGreaterEqual(len(output.strip()), 300)
        for line in PDF_LINES:
            self.assertIn(line, output)


if __name__ == "__main__":
    unittest.main()
