"""SSH key management, Ed25519 generation, ssh-agent setup, and GitHub SSH testing."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .logger import AxionLogger


def get_ssh_dir() -> Path:
    return Path.home() / ".ssh"


def list_existing_ssh_keys(ssh_dir: Optional[Path] = None) -> List[Path]:
    """Return existing public key files (.pub) in ~/.ssh."""
    target = ssh_dir or get_ssh_dir()
    if not target.is_dir():
        return []
    preferred = ["id_ed25519.pub", "id_rsa.pub", "id_ecdsa.pub"]
    found: List[Path] = []
    for name in preferred:
        p = target / name
        if p.is_file():
            found.append(p)
    for p in sorted(target.glob("*.pub")):
        if p not in found:
            found.append(p)
    return found


def generate_ed25519_key(
    email: str,
    logger: AxionLogger,
    key_path: Optional[Path] = None,
    passphrase: str = "",
    overwrite: bool = False,
) -> Optional[Path]:
    """Generate an Ed25519 SSH key pair and return the .pub path (never exposes private key)."""
    if not shutil.which("ssh-keygen"):
        logger.error("ssh-keygen was not found in PATH.")
        return None

    ssh_dir = get_ssh_dir()
    ssh_dir.mkdir(parents=True, exist_ok=True)
    priv = key_path or (ssh_dir / "id_ed25519")
    pub = Path(str(priv) + ".pub")

    if priv.exists() and not overwrite:
        logger.warn(f"SSH key already exists at {priv}; refusing to overwrite without approval.")
        return pub if pub.exists() else None

    cmd = ["ssh-keygen", "-t", "ed25519", "-C", email, "-f", str(priv), "-N", passphrase]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            logger.error(f"ssh-keygen failed: {proc.stderr.strip()}")
            return None
        logger.ok(f"Generated Ed25519 SSH key: {pub}")
        return pub
    except (OSError, subprocess.SubprocessError) as exc:
        logger.error(f"Failed to run ssh-keygen: {exc}")
        return None


def ensure_ssh_agent_with_key(priv_key: Path, logger: AxionLogger) -> None:
    """Best-effort attempt to add key to ssh-agent on Windows."""
    if not shutil.which("ssh-add"):
        return
    try:
        proc = subprocess.run(["ssh-add", str(priv_key)], capture_output=True, text=True, timeout=15)
        if proc.returncode == 0:
            logger.ok("Added SSH key to ssh-agent.")
        else:
            logger.info("ssh-agent not active or key requires passphrase on use.")
    except (OSError, subprocess.SubprocessError):
        pass


def test_github_ssh(timeout: int = 15) -> Tuple[bool, str]:
    """Test SSH connectivity to GitHub via `ssh -T git@github.com`."""
    if not shutil.which("ssh"):
        return False, "ssh executable not found in PATH."
    try:
        proc = subprocess.run(
            ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "git@github.com"],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        combined = f"{proc.stdout}\n{proc.stderr}".strip()
        # GitHub returns exit code 1 with "successfully authenticated"
        if "successfully authenticated" in combined.lower():
            return True, combined
        return False, combined or f"ssh exited with code {proc.returncode}"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def setup_ssh_interactive(
    email: str,
    logger: AxionLogger,
    input_fn: Callable[[str], str] = input,
    getpass_fn: Optional[Callable[[str], str]] = None,
) -> bool:
    """Interactive SSH key selection/generation and GitHub verification."""
    import getpass

    gp = getpass_fn or getpass.getpass
    keys = list_existing_ssh_keys()
    selected_pub: Optional[Path] = None

    if keys:
        print("\n  Existing SSH public keys found:")
        for idx, k in enumerate(keys, 1):
            print(f"    [{idx}] {k}")
        print(f"    [{len(keys) + 1}] Generate a new Ed25519 key")
        choice = input_fn("  Select option [1]: ").strip() or "1"
        if choice.isdigit() and 1 <= int(choice) <= len(keys):
            selected_pub = keys[int(choice) - 1]
        elif choice == str(len(keys) + 1):
            selected_pub = _prompt_generate_key(email, logger, input_fn, gp)
        else:
            logger.warn("Invalid selection.")
            return False
    else:
        ans = input_fn("  No SSH keys found. Generate a new Ed25519 key? [Y/n]: ").strip().lower()
        if ans in ("n", "no"):
            return False
        selected_pub = _prompt_generate_key(email, logger, input_fn, gp)

    if not selected_pub or not selected_pub.exists():
        return False

    priv = Path(str(selected_pub)[:-4]) if str(selected_pub).endswith(".pub") else selected_pub
    ensure_ssh_agent_with_key(priv, logger)

    pub_content = selected_pub.read_text(encoding="utf-8", errors="ignore").strip()
    print("\n  Add this public key to GitHub (Settings -> SSH and GPG keys -> New SSH key):")
    print("  ------------------------------------------------------------------------")
    print(f"  {pub_content}")
    print("  ------------------------------------------------------------------------")
    input_fn("  Press Enter once you have added the key to GitHub (or to test now)...")

    ok, msg = test_github_ssh()
    if ok:
        logger.ok("GitHub SSH authentication verified.")
        return True
    logger.warn(f"SSH test did not confirm authentication: {msg}")
    return False


def _prompt_generate_key(
    email: str,
    logger: AxionLogger,
    input_fn: Callable[[str], str],
    gp: Callable[[str], str],
) -> Optional[Path]:
    default_priv = get_ssh_dir() / "id_ed25519"
    overwrite = False
    if default_priv.exists():
        ans = input_fn(f"  {default_priv} already exists. Overwrite it? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):
            custom = input_fn("  Enter custom key filename (e.g. id_ed25519_axion): ").strip()
            if not custom:
                return None
            default_priv = get_ssh_dir() / custom
        else:
            overwrite = True
    passphrase = gp("  Enter passphrase (leave empty for none): ")
    return generate_ed25519_key(email, logger, key_path=default_priv, passphrase=passphrase, overwrite=overwrite)
