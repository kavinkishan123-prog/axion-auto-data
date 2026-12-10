import tempfile
import unittest
from pathlib import Path

from launcher.configuration import ConfigManager, LauncherConfig, RepositoryConfig, UserConfig


class TestConfiguration(unittest.TestCase):
    def test_creates_defaults_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            l_cfg, u_cfg, r_cfg = mgr.load_all()
            self.assertEqual(l_cfg.default_remote, "origin")
            self.assertEqual(l_cfg.auth_method, "https")
            self.assertEqual(u_cfg.default_branch, "main")
            self.assertFalse(u_cfg.setup_completed)
            self.assertTrue((Path(tmp) / "launcher.cfg").exists())
            self.assertTrue((Path(tmp) / "user.cfg").exists())
            self.assertTrue((Path(tmp) / "repository.cfg").exists())

    def test_migration_creates_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp)
            (cfg_dir / "launcher.cfg").write_text("GIT_REMOTE=upstream\nAUTO_PUSH_PENDING=0\n", encoding="utf-8")
            mgr = ConfigManager(cfg_dir)
            l_cfg, _, _ = mgr.load_all()
            self.assertEqual(l_cfg.default_remote, "upstream")
            self.assertFalse(l_cfg.auto_push)
            backups = list((cfg_dir / "backups").glob("*"))
            self.assertTrue(len(backups) >= 1)

    def test_invalid_config_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp)
            (cfg_dir / "launcher.cfg").write_text("CONFIG_VERSION=2\nAUTH_METHOD=ftp\n", encoding="utf-8")
            mgr = ConfigManager(cfg_dir)
            with self.assertRaises(ValueError):
                mgr.load_all()

    def test_reset_restores_defaults_and_backs_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            l, u, r = mgr.load_all()
            l.auth_method = "ssh"
            u.setup_completed = True
            mgr.save_all(l, u, r)
            l2, u2, _ = mgr.reset()
            self.assertEqual(l2.auth_method, "https")
            self.assertFalse(u2.setup_completed)


if __name__ == "__main__":
    unittest.main()
