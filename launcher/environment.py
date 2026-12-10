"""Environment detection for Windows, Git, Python, GCM, and Git identity."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class EnvironmentStatus:
    os_name: str
    os_version: str
    arch: str
    git_installed: bool
    git_version: str
    git_path: str
    python_installed: bool
    python_version: str
    python_path: str
    gcm_installed: bool
    gcm_info: str
    git_user_name: str
    git_user_email: str
    winget_available: bool


def _run_quick(cmd: list[str], timeout: int = 10) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def find_git_executable() -> Optional[str]:
    found = shutil.which("git")
    if found:
        return found
    if sys.platform == "win32":
        candidates = [
            r"C:\Program Files\Git\cmd\git.exe",
            r"C:\Program Files\Git\bin\git.exe",
            r"C:\Program Files (x86)\Git\cmd\git.exe",
        ]
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            candidates.append(os.path.join(local, "Programs", "Git", "cmd", "git.exe"))
        for c in candidates:
            if os.path.isfile(c):
                return c
    return None


def detect_gcm(git_exe: Optional[str]) -> Tuple[bool, str]:
    if not git_exe:
        return False, "Git missing"
    rc, out, _ = _run_quick([git_exe, "config", "--get", "credential.helper"])
    if rc == 0 and out:
        return True, f"helper={out}"
    gcm_bin = shutil.which("git-credential-manager")
    if gcm_bin:
        return True, gcm_bin
    if sys.platform == "win32":
        win_gcm = r"C:\Program Files\Git\mingw64\bin\git-credential-manager.exe"
        if os.path.isfile(win_gcm):
            return True, "available (unconfigured)"
    return False, "Not configured"


def detect_environment(min_py: Tuple[int, int] = (3, 8)) -> EnvironmentStatus:
    git_exe = find_git_executable()
    git_ver = ""
    git_installed = False
    user_name = ""
    user_email = ""

    if git_exe:
        rc, out, _ = _run_quick([git_exe, "--version"])
        if rc == 0 and out:
            git_installed = True
            git_ver = out
            _, user_name, _ = _run_quick([git_exe, "config", "user.name"])
            _, user_email, _ = _run_quick([git_exe, "config", "user.email"])

    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = (sys.version_info.major, sys.version_info.minor) >= min_py
    gcm_ok, gcm_info = detect_gcm(git_exe)
    winget_ok = shutil.which("winget") is not None

    return EnvironmentStatus(
        os_name=platform.system(),
        os_version=platform.version(),
        arch=platform.machine(),
        git_installed=git_installed,
        git_version=git_ver,
        git_path=git_exe or "",
        python_installed=py_ok,
        python_version=py_ver,
        python_path=sys.executable,
        gcm_installed=gcm_ok,
        gcm_info=gcm_info,
        git_user_name=user_name,
        git_user_email=user_email,
        winget_available=winget_ok,
    )
