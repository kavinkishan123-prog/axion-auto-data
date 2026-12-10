"""Structured configuration management for launcher, user, and repository settings."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple


CONFIG_VERSION = "2"


@dataclass
class LauncherConfig:
    config_version: str = CONFIG_VERSION
    min_py_major: int = 3
    min_py_minor: int = 8
    default_remote: str = "origin"
    auth_method: str = "https"  # "https" or "ssh"
    auto_install: bool = True
    auto_commit: bool = True
    auto_push: bool = True
    verify_remote_auth: bool = True
    max_log_files: int = 20
    python_override: str = ""


@dataclass
class UserConfig:
    config_version: str = CONFIG_VERSION
    default_branch: str = "main"
    commit_message_prefix: str = "chore(sync)"
    commit_template: str = "{type}: {summary}"
    group_commits: bool = True
    auto_stage_all: bool = True
    setup_completed: bool = False


@dataclass
class RepositoryConfig:
    config_version: str = CONFIG_VERSION
    remote_name: str = "origin"
    target_branch: str = "main"
    remote_url: str = ""


def _parse_kv_file(path: Path) -> Dict[str, str]:
    data: Dict[str, str] = {}
    if not path.exists():
        return data
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        data[key.strip().lower()] = val.strip()
    return data


def _to_bool(val: str, default: bool) -> bool:
    low = val.strip().lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    return default


def _to_int(val: str, default: int) -> int:
    try:
        return int(val.strip())
    except ValueError:
        return default


def _write_kv_file(path: Path, header: str, values: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {header}", "# Do NOT store tokens, passwords, or private keys in this file.", ""]
    for key, val in values.items():
        if isinstance(val, bool):
            out = "true" if val else "false"
        else:
            out = str(val)
        lines.append(f"{key.upper()}={out}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class ConfigManager:
    """Loads, validates, migrates, backs up, and saves AXION configuration files."""

    def __init__(self, config_dir: Path) -> None:
        self.config_dir = Path(config_dir)
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.launcher_path = self.config_dir / "launcher.cfg"
        self.user_path = self.config_dir / "user.cfg"
        self.repo_path = self.config_dir / "repository.cfg"

    def backup_existing(self) -> Optional[Path]:
        """Back up existing config files before migration or reset."""
        existing = [p for p in (self.launcher_path, self.user_path, self.repo_path) if p.exists()]
        if not existing:
            return None
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = self.config_dir / "backups" / ts
        backup_dir.mkdir(parents=True, exist_ok=True)
        for src in existing:
            shutil.copy2(src, backup_dir / src.name)
        return backup_dir

    def load_all(self) -> Tuple[LauncherConfig, UserConfig, RepositoryConfig]:
        """Load all three config files, migrating v1 keys if needed."""
        raw_l = _parse_kv_file(self.launcher_path)
        raw_u = _parse_kv_file(self.user_path)
        raw_r = _parse_kv_file(self.repo_path)

        # Migrate v1 launcher.cfg keys if present
        needs_migration = self.launcher_path.exists() and raw_l.get("config_version") != CONFIG_VERSION
        if needs_migration:
            self.backup_existing()

        launcher = LauncherConfig(
            config_version=CONFIG_VERSION,
            min_py_major=_to_int(raw_l.get("min_py_major", "3"), 3),
            min_py_minor=_to_int(raw_l.get("min_py_minor", "8"), 8),
            default_remote=raw_l.get("default_remote", raw_l.get("git_remote", "origin")) or "origin",
            auth_method=raw_l.get("auth_method", "https").lower() or "https",
            auto_install=_to_bool(raw_l.get("auto_install", "true"), True),
            auto_commit=_to_bool(raw_l.get("auto_commit", "true"), True),
            auto_push=_to_bool(raw_l.get("auto_push", raw_l.get("auto_push_pending", "true")), True),
            verify_remote_auth=_to_bool(raw_l.get("verify_remote_auth", "true"), True),
            max_log_files=_to_int(raw_l.get("max_log_files", "20"), 20),
            python_override=raw_l.get("python_override", ""),
        )

        user = UserConfig(
            config_version=CONFIG_VERSION,
            default_branch=raw_u.get("default_branch", "main") or "main",
            commit_message_prefix=raw_u.get("commit_message_prefix", "chore(sync)") or "chore(sync)",
            commit_template=raw_u.get("commit_template", "{type}: {summary}") or "{type}: {summary}",
            group_commits=_to_bool(raw_u.get("group_commits", "true"), True),
            auto_stage_all=_to_bool(raw_u.get("auto_stage_all", "true"), True),
            setup_completed=_to_bool(raw_u.get("setup_completed", "false"), False),
        )

        repo = RepositoryConfig(
            config_version=CONFIG_VERSION,
            remote_name=raw_r.get("remote_name", launcher.default_remote) or "origin",
            target_branch=raw_r.get("target_branch", user.default_branch) or "main",
            remote_url=raw_r.get("remote_url", ""),
        )

        self.validate(launcher, user, repo)

        if needs_migration or not self.launcher_path.exists() or not self.user_path.exists() or not self.repo_path.exists():
            self.save_all(launcher, user, repo)

        return launcher, user, repo

    @staticmethod
    def validate(launcher: LauncherConfig, user: UserConfig, repo: RepositoryConfig) -> None:
        if launcher.min_py_major < 3 or (launcher.min_py_major == 3 and launcher.min_py_minor < 8):
            raise ValueError("Minimum Python version must be 3.8 or higher.")
        if launcher.auth_method not in ("https", "ssh"):
            raise ValueError(f"Invalid auth_method '{launcher.auth_method}'. Must be 'https' or 'ssh'.")
        if not launcher.default_remote.strip():
            raise ValueError("default_remote cannot be empty.")
        if not user.default_branch.strip():
            raise ValueError("default_branch cannot be empty.")
        if not repo.remote_name.strip():
            raise ValueError("remote_name cannot be empty.")
        if launcher.max_log_files < 1:
            raise ValueError("max_log_files must be at least 1.")

    def save_all(self, launcher: LauncherConfig, user: UserConfig, repo: RepositoryConfig) -> None:
        self.validate(launcher, user, repo)
        _write_kv_file(self.launcher_path, "AXION Launcher System Configuration", asdict(launcher))
        _write_kv_file(self.user_path, "AXION User Preferences", asdict(user))
        _write_kv_file(self.repo_path, "AXION Repository Settings", asdict(repo))

    def reset(self) -> Tuple[LauncherConfig, UserConfig, RepositoryConfig]:
        """Back up current config and reset all files to defaults."""
        self.backup_existing()
        launcher, user, repo = LauncherConfig(), UserConfig(), RepositoryConfig()
        self.save_all(launcher, user, repo)
        return launcher, user, repo
