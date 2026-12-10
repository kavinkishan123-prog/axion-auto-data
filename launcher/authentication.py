"""GitHub authentication management for HTTPS (GCM) and SSH."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Callable, Optional, Tuple

from .logger import AxionLogger
from .security import sanitize_url
from .ssh_manager import setup_ssh_interactive, test_github_ssh


def configure_gcm_helper(git_exe: str, logger: AxionLogger, scope: str = "global") -> bool:
    """Configure Git Credential Manager as the credential helper."""
    flag = "--global" if scope == "global" else "--local"
    try:
        proc = subprocess.run(
            [git_exe, "config", flag, "credential.helper", "manager"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0:
            logger.ok(f"Configured credential.helper=manager ({scope}).")
            return True
        logger.warn(f"Could not set credential.helper ({scope}): {proc.stderr.strip()}")
        return False
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warn(f"Failed configuring credential.helper: {exc}")
        return False


def check_https_remote_auth(
    git_exe: str,
    repo_dir: Path,
    remote_name: str,
    allow_prompt: bool = False,
    timeout: int = 30,
) -> Tuple[bool, str]:
    """Verify remote connectivity/auth via `git ls-remote`."""
    env = os.environ.copy()
    if not allow_prompt:
        env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            [git_exe, "ls-remote", remote_name],
            cwd=str(repo_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0:
            return True, "Authenticated"
        return False, proc.stderr.strip() or proc.stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def trigger_browser_oauth(git_exe: str, repo_dir: Path, remote_name: str, logger: AxionLogger) -> Tuple[bool, str]:
    """Run interactive `git ls-remote` so Git Credential Manager opens the browser OAuth flow."""
    logger.info("Opening GitHub OAuth sign-in via Git Credential Manager...")
    try:
        proc = subprocess.run(
            [git_exe, "ls-remote", remote_name],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=180,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0:
            logger.ok("GitHub HTTPS authentication succeeded.")
            return True, "Authenticated"
        return False, proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def convert_remote_url(url: str, target_method: str) -> str:
    """Convert a GitHub remote URL between HTTPS and SSH formats."""
    clean = url.strip()
    if target_method == "ssh":
        if clean.startswith("https://github.com/"):
            path = clean[len("https://github.com/") :]
            if not path.endswith(".git"):
                path += ".git"
            return f"git@github.com:{path}"
    elif target_method == "https":
        if clean.startswith("git@github.com:"):
            path = clean[len("git@github.com:") :]
            if not path.endswith(".git"):
                path += ".git"
            return f"https://github.com/{path}"
    return clean


def ensure_authentication(
    git_exe: str,
    repo_dir: Path,
    remote_name: str,
    remote_url: str,
    auth_method: str,
    user_email: str,
    logger: AxionLogger,
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
) -> Tuple[bool, str]:
    """Verify or establish GitHub authentication using HTTPS (GCM) or SSH."""
    if auth_method == "ssh":
        ok, msg = test_github_ssh()
        if ok:
            logger.ok("GitHub SSH authentication is active.")
            return True, ""
        if not interactive:
            return False, msg
        if setup_ssh_interactive(user_email, logger, input_fn=input_fn):
            return True, ""
        return False, msg

    # HTTPS + GCM
    configure_gcm_helper(git_exe, logger, scope="global")
    ok, msg = check_https_remote_auth(git_exe, repo_dir, remote_name, allow_prompt=False)
    if ok:
        logger.ok(f"Remote '{remote_name}' authenticated ({sanitize_url(remote_url)}).")
        return True, ""

    if interactive:
        ans = input_fn("  GitHub authentication required. Open browser sign-in now? [Y/n]: ").strip().lower()
        if ans not in ("n", "no"):
            ok2, msg2 = trigger_browser_oauth(git_exe, repo_dir, remote_name, logger)
            if ok2:
                return True, ""
            return False, msg2
    return False, msg
