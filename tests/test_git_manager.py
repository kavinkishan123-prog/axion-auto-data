import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher import EXIT_AUTH_FAILURE, EXIT_NETWORK_FAILURE, EXIT_PUSH_REJECTED, EXIT_SECURITY_FAILED, EXIT_SUCCESS
from launcher.diagnostics import classify_git_error
from launcher.git_manager import synchronize_repository
from launcher.logger import AxionLogger
from launcher.repository import RepoState


class TestGitManager(unittest.TestCase):
    def test_error_classification(self):
        self.assertEqual(classify_git_error("fatal: Authentication failed for 'https://github.com/'")[0], EXIT_AUTH_FAILURE)
        self.assertEqual(classify_git_error("fatal: Could not resolve host: github.com")[0], EXIT_NETWORK_FAILURE)
        self.assertEqual(classify_git_error("! [rejected] main -> main (non-fast-forward)")[0], EXIT_PUSH_REJECTED)

    def test_diverged_branch_stops_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger = AxionLogger(Path(tmp) / "logs", color=False)
            state_pre = RepoState(is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git")
            state_diverged = RepoState(
                is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git", upstream="origin/main", behind=2, ahead=1
            )
            with patch("launcher.git_manager.inspect_repository", side_effect=[state_pre, state_diverged]), \
                 patch("launcher.git_manager._git_run", return_value=(0, "", "")):
                rc = synchronize_repository("git", Path(tmp), "origin", "chore(sync)", True, True, logger)
                self.assertEqual(rc, EXIT_PUSH_REJECTED)

    def test_blocks_sensitive_only_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "space path repo"
            repo.mkdir()
            (repo / ".env").write_text("SECRET=123", encoding="utf-8")
            logger = AxionLogger(repo / "logs", color=False)
            state_pre = RepoState(is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git")
            with patch("launcher.git_manager.inspect_repository", return_value=state_pre), \
                 patch("launcher.git_manager._git_run", return_value=(0, "?? .env", "")):
                rc = synchronize_repository("git", repo, "origin", "chore(sync)", True, True, logger)
                self.assertEqual(rc, EXIT_SECURITY_FAILED)

    def test_commit_and_push_success_with_spaces_in_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "my repo with spaces"
            repo.mkdir()
            (repo / "data.txt").write_text("hello", encoding="utf-8")
            logger = AxionLogger(repo / "logs", color=False)
            state_pre = RepoState(is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git")
            state_ahead = RepoState(
                is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git", upstream="origin/main", ahead=1
            )
            state_synced = RepoState(
                is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git", upstream="origin/main", ahead=0
            )
            with patch("launcher.git_manager.inspect_repository", side_effect=[state_pre, state_ahead, state_synced]), \
                 patch("launcher.git_manager._git_run") as mock_run:
                mock_run.side_effect = [
                    (0, " M data.txt", ""),  # status --porcelain
                    (0, "", ""),             # git add
                    (1, "", ""),             # git diff --cached --quiet (1 = has changes)
                    (0, "", ""),             # git commit
                    (0, "", ""),             # git push
                ]
                rc = synchronize_repository("git", repo, "origin", "chore(sync)", True, True, logger)
                self.assertEqual(rc, EXIT_SUCCESS)


if __name__ == "__main__":
    unittest.main()
