import unittest
from unittest.mock import patch

from launcher import environment, installer
from launcher.logger import AxionLogger
from pathlib import Path
import tempfile


class TestEnvironment(unittest.TestCase):
    def test_detect_environment_with_git_present(self):
        with patch("launcher.environment.find_git_executable", return_value=r"C:\Program Files\Git\cmd\git.exe"), \
             patch("launcher.environment._run_quick") as mock_run, \
             patch("launcher.environment.shutil.which", return_value=r"C:\Windows\System32\winget.exe"):
            mock_run.side_effect = [
                (0, "git version 2.56.1.windows.2", ""),
                (0, "Test User", ""),
                (0, "test@example.com", ""),
                (0, "manager", ""),
            ]
            status = environment.detect_environment((3, 8))
            self.assertTrue(status.git_installed)
            self.assertEqual(status.git_user_name, "Test User")
            self.assertEqual(status.git_user_email, "test@example.com")
            self.assertTrue(status.gcm_installed)
            self.assertTrue(status.python_installed)
            self.assertTrue(status.winget_available)

    def test_detect_environment_missing_git(self):
        with patch("launcher.environment.find_git_executable", return_value=None), \
             patch("launcher.environment.shutil.which", return_value=None):
            status = environment.detect_environment((3, 8))
            self.assertFalse(status.git_installed)
            self.assertFalse(status.gcm_installed)
            self.assertFalse(status.winget_available)

    def test_installer_missing_git_declined(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger = AxionLogger(Path(tmp) / "logs", color=False)
            with patch("launcher.installer.find_git_executable", return_value=None):
                res = installer.ensure_git_installed(
                    logger, winget_available=True, auto_install=True, interactive=True, input_fn=lambda _: "n"
                )
                self.assertIsNone(res)


if __name__ == "__main__":
    unittest.main()
