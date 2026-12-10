"""Automatic dependency installation via Windows winget with PATH refresh."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Callable, Optional

from .environment import find_git_executable
from .logger import AxionLogger


def refresh_windows_path() -> None:
    """Reload User and Machine PATH from Windows Registry into current process."""
    if sys.platform != "win32":
        return
    try:
        import winreg

        parts = []
        for root, subkey in (
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            (winreg.HKEY_CURRENT_USER, r"Environment"),
        ):
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "Path")
                    if val:
                        parts.append(os.path.expandvars(val))
            except OSError:
                pass
        if parts:
            os.environ["PATH"] = ";".join(parts) + ";" + os.environ.get("PATH", "")
    except Exception:
        pass


def install_with_winget(
    package_id: str,
    display_name: str,
    logger: AxionLogger,
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Prompt user (if interactive) and install an official package via winget."""
    if interactive:
        ans = input_fn(f"  Install {display_name} via winget? [Y/n]: ").strip().lower()
        if ans in ("n", "no"):
            logger.warn(f"User declined {display_name} installation.")
            return False

    logger.info(f"Installing {display_name} ({package_id}) via winget...")
    cmd = [
        "winget",
        "install",
        "--id",
        package_id,
        "-e",
        "--source",
        "winget",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]
    try:
        proc = subprocess.run(cmd, timeout=600)
        if proc.returncode != 0:
            logger.error(f"winget exited with code {proc.returncode} while installing {display_name}.")
            return False
    except (OSError, subprocess.SubprocessError) as exc:
        logger.error(f"Failed to run winget for {display_name}: {exc}")
        return False

    refresh_windows_path()
    logger.ok(f"{display_name} installed.")
    return True


def ensure_git_installed(
    logger: AxionLogger,
    winget_available: bool,
    auto_install: bool = True,
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
) -> Optional[str]:
    """Ensure Git is installed and return the executable path, or None."""
    git_exe = find_git_executable()
    if git_exe:
        return git_exe

    if not auto_install or not winget_available:
        logger.error("Git is missing and automatic winget installation is unavailable.")
        print("  Manual install: https://git-scm.com/download/win")
        return None

    if install_with_winget("Git.Git", "Git for Windows", logger, interactive=interactive, input_fn=input_fn):
        git_exe = find_git_executable()
        if git_exe:
            return git_exe
        logger.warn("Git installed, but terminal restart may be required for PATH.")
    return None
