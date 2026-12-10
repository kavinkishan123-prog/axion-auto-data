import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from launcher import authentication, ssh_manager
from launcher.logger import AxionLogger


class TestAuthentication(unittest.TestCase):
    def test_convert_remote_url(self):
        self.assertEqual(
            authentication.convert_remote_url("https://github.com/user/repo", "ssh"),
            "git@github.com:user/repo.git",
        )
        self.assertEqual(
            authentication.convert_remote_url("git@github.com:user/repo.git", "https"),
            "https://github.com/user/repo.git",
        )

    def test_https_existing_auth(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger = AxionLogger(Path(tmp) / "logs", color=False)
            with patch("launcher.authentication.configure_gcm_helper", return_value=True), \
                 patch("launcher.authentication.check_https_remote_auth", return_value=(True, "Authenticated")):
                ok, err = authentication.ensure_authentication(
                    "git", Path(tmp), "origin", "https://github.com/u/r.git", "https", "u@e.com", logger, interactive=False
                )
                self.assertTrue(ok)
                self.assertEqual(err, "")

    def test_https_first_time_browser_oauth(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger = AxionLogger(Path(tmp) / "logs", color=False)
            with patch("launcher.authentication.configure_gcm_helper", return_value=True), \
                 patch("launcher.authentication.check_https_remote_auth", return_value=(False, "Authentication failed")), \
                 patch("launcher.authentication.trigger_browser_oauth", return_value=(True, "Authenticated")):
                ok, _ = authentication.ensure_authentication(
                    "git", Path(tmp), "origin", "https://github.com/u/r.git", "https", "u@e.com", logger,
                    interactive=True, input_fn=lambda _: "y"
                )
                self.assertTrue(ok)

    def test_ssh_key_listing_and_generation_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            ssh_dir = Path(tmp)
            priv = ssh_dir / "id_ed25519"
            pub = ssh_dir / "id_ed25519.pub"
            priv.write_text("PRIVATE", encoding="utf-8")
            pub.write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItest user@host", encoding="utf-8")

            keys = ssh_manager.list_existing_ssh_keys(ssh_dir)
            self.assertEqual(keys, [pub])

            logger = AxionLogger(Path(tmp) / "logs", color=False)
            with patch("launcher.ssh_manager.shutil.which", return_value="ssh-keygen"):
                res = ssh_manager.generate_ed25519_key("u@e.com", logger, key_path=priv, overwrite=False)
                self.assertEqual(res, pub)
                self.assertEqual(priv.read_text(encoding="utf-8"), "PRIVATE")

    def test_ssh_connectivity_check(self):
        mock_proc = MagicMock(returncode=1, stdout="", stderr="Hi user! You've successfully authenticated, but GitHub does not provide shell access.")
        with patch("launcher.ssh_manager.shutil.which", return_value="ssh"), \
             patch("launcher.ssh_manager.subprocess.run", return_value=mock_proc):
            ok, msg = ssh_manager.test_github_ssh()
            self.assertTrue(ok)
            self.assertIn("successfully authenticated", msg)


if __name__ == "__main__":
    unittest.main()
