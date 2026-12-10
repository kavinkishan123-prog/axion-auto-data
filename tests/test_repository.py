import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher.bootstrap import ensure_repo_git_identity
from launcher.logger import AxionLogger
from launcher.repository import inspect_repository, is_valid_github_or_git_url, setup_repository_interactive


class TestRepository(unittest.TestCase):
    def test_url_validation(self):
        self.assertTrue(is_valid_github_or_git_url("https://github.com/user/repo.git"))
        self.assertTrue(is_valid_github_or_git_url("git@github.com:user/repo.git"))
        self.assertFalse(is_valid_github_or_git_url("not-a-url"))

    def test_inspect_non_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("launcher.repository._git", return_value=(128, "", "not a git repository")):
                state = inspect_repository("git", Path(tmp))
                self.assertFalse(state.is_valid_repo)

    def test_inspect_valid_repo_ahead_behind_and_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("launcher.repository._git") as mock_git:
                mock_git.side_effect = [
                    (0, "true", ""),                        # is-inside-work-tree
                    (0, "main", ""),                        # symbolic-ref
                    (0, "abc123", ""),                      # rev-parse HEAD
                    (0, "origin", ""),                      # remote
                    (0, "https://github.com/u/r.git", ""),  # remote get-url
                    (0, "origin/main", ""),                 # upstream
                    (0, "1\t3", ""),                        # rev-list behind/ahead
                    (0, "M  a.py\n?? b.txt", ""),           # status --porcelain
                ]
                state = inspect_repository("git", Path(tmp))
                self.assertTrue(state.is_valid_repo)
                self.assertEqual(state.branch, "main")
                self.assertEqual(state.behind, 1)
                self.assertEqual(state.ahead, 3)
                self.assertEqual(state.staged_count, 1)
                self.assertEqual(state.untracked_count, 1)

    def test_setup_cancelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger = AxionLogger(Path(tmp) / "logs", color=False)
            res = setup_repository_interactive("git", Path(tmp), "origin", "main", logger, input_fn=lambda _: "4")
            self.assertIsNone(res)

    def test_missing_identity_fails_in_non_interactive(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger = AxionLogger(Path(tmp) / "logs", color=False)
            with patch("launcher.bootstrap._get_repo_identity", return_value=("", "")):
                res = ensure_repo_git_identity("git", Path(tmp), logger, interactive=False)
                self.assertIsNone(res)


if __name__ == "__main__":
    unittest.main()
