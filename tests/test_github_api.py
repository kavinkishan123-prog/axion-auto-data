import unittest
from unittest.mock import MagicMock, patch

from launcher import github_api


class TestGitHubAPI(unittest.TestCase):
    def test_get_gcm_credentials_parses_output(self):
        mock_proc = MagicMock(returncode=0, stdout="protocol=https\nhost=github.com\nusername=kavin\npassword=gho_testtoken123\n", stderr="")
        with patch("launcher.github_api.subprocess.run", return_value=mock_proc):
            user, token, err = github_api.get_gcm_credentials("git")
            self.assertEqual(user, "kavin")
            self.assertEqual(token, "gho_testtoken123")
            self.assertEqual(err, "")

    def test_fetch_github_user_falls_back_to_emails_endpoint(self):
        with patch("launcher.github_api._github_request") as mock_req:
            mock_req.side_effect = [
                (200, {"login": "kavin", "email": None}, ""),
                (200, {"items": [{"email": "kavin@example.com", "primary": True, "verified": True}]}, ""),
            ]
            login, email, err = github_api.fetch_github_user("tok")
            self.assertEqual(login, "kavin")
            self.assertEqual(email, "kavin@example.com")
            self.assertEqual(err, "")

    def test_ensure_github_repo_creates_when_404(self):
        with patch("launcher.github_api._github_request") as mock_req:
            mock_req.side_effect = [
                (404, {}, "Not Found"),
                (201, {"clone_url": "https://github.com/kavin/axion-auto-data.git"}, ""),
            ]
            url, created, err = github_api.ensure_github_repo("tok", "kavin", "axion-auto-data")
            self.assertEqual(url, "https://github.com/kavin/axion-auto-data.git")
            self.assertTrue(created)
            self.assertEqual(err, "")

    def test_ensure_github_repo_uses_existing_when_200(self):
        with patch("launcher.github_api._github_request", return_value=(200, {"clone_url": "https://github.com/kavin/test12.git"}, "")):
            url, created, err = github_api.ensure_github_repo("tok", "kavin", "test12")
            self.assertEqual(url, "https://github.com/kavin/test12.git")
            self.assertFalse(created)
            self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()
