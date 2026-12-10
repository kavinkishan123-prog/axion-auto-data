import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from launcher import EXIT_USER_CANCELLED
from launcher.commit_intelligence import build_change_groups, format_commit_message
from launcher.git_manager import synchronize_repository
from launcher.logger import AxionLogger
from launcher.repository import RepoState


class TestCommitIntelligence(unittest.TestCase):
    def test_groups_related_changes_logically(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = [
                "launcher/bootstrap.py",
                "launcher/git_manager.py",
                "config/launcher.cfg",
                "tests/test_security.py",
                "README.md",
            ]
            with patch("launcher.commit_intelligence.subprocess.run", return_value=MagicMock(returncode=0, stdout="")):
                groups = build_change_groups("git", Path(tmp), files, template="{type}({scope}): {summary}")
            keys = [g.group_key for g in groups]
            self.assertEqual(keys, ["launcher", "config", "tests", "docs"])
            self.assertEqual(groups[1].commit_type, "chore")
            self.assertEqual(groups[2].commit_type, "test")
            self.assertEqual(groups[3].commit_type, "docs")
            self.assertIn("docs(docs): update README documentation", groups[3].message)

    def test_diff_infers_fix_and_feat(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix_diff = "+def handle_error():\n+    # fix missing upstream\n"
            with patch("launcher.commit_intelligence.subprocess.run", return_value=MagicMock(returncode=0, stdout=fix_diff)):
                groups = build_change_groups("git", Path(tmp), ["launcher/git_manager.py"])
            self.assertEqual(groups[0].commit_type, "fix")

            feat_diff = "+def new_helper():\n+    return 1\n"
            with patch("launcher.commit_intelligence.subprocess.run", return_value=MagicMock(returncode=0, stdout=feat_diff)):
                groups = build_change_groups("git", Path(tmp), ["launcher/git_manager.py"])
            self.assertEqual(groups[0].commit_type, "feat")

    def test_custom_template_fallback_on_invalid_key(self):
        self.assertEqual(
            format_commit_message("{bad_key}", "chore", "config", "update cfg"),
            "chore: update cfg",
        )

    def test_interactive_preview_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "README.md").write_text("# Hi", encoding="utf-8")
            logger = AxionLogger(repo / "logs", color=False)
            state = RepoState(is_valid_repo=True, branch="main", remote_url="https://github.com/u/r.git")
            with patch("launcher.git_manager.inspect_repository", return_value=state), \
                 patch("launcher.git_manager._git_run", return_value=(0, " M README.md", "")), \
                 patch("launcher.commit_intelligence.subprocess.run", return_value=MagicMock(returncode=0, stdout="")):
                rc = synchronize_repository(
                    "git", repo, "origin", "chore(sync)", True, True, logger,
                    interactive=True, input_fn=lambda _: "n"
                )
                self.assertEqual(rc, EXIT_USER_CANCELLED)


if __name__ == "__main__":
    unittest.main()
