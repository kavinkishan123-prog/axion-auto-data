import tempfile
import unittest
from pathlib import Path

from launcher.security import filter_safe_files, is_sensitive_filename, sanitize_text, sanitize_url


class TestSecurity(unittest.TestCase):
    def test_sensitive_filenames(self):
        self.assertTrue(is_sensitive_filename(".env"))
        self.assertTrue(is_sensitive_filename("config/.env.local"))
        self.assertTrue(is_sensitive_filename("keys/id_ed25519"))
        self.assertTrue(is_sensitive_filename("cert.pem"))
        self.assertTrue(is_sensitive_filename("private.key"))
        self.assertFalse(is_sensitive_filename("data.txt"))
        self.assertFalse(is_sensitive_filename("main.py"))

    def test_secret_content_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "notes.txt").write_text("token=ghp_1234567890abcdefghij1234567890", encoding="utf-8")
            (root / "safe.txt").write_text("Commit at 2026-12-11", encoding="utf-8")
            safe, blocked = filter_safe_files(root, ["notes.txt", "safe.txt"])
            self.assertEqual(safe, ["safe.txt"])
            self.assertEqual(blocked, ["notes.txt"])

    def test_url_and_text_redaction(self):
        self.assertEqual(
            sanitize_url("https://user:ghp_secret@github.com/a/b.git"),
            "https://***@github.com/a/b.git",
        )
        self.assertEqual(
            sanitize_text("err ghp_abcdefghijklmnopqrstuvwxyz1234"),
            "err [REDACTED]",
        )


if __name__ == "__main__":
    unittest.main()
