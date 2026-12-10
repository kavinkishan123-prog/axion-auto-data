"""Smart Git repository detection and interactive initialization/connection."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .logger import AxionLogger
from .security import sanitize_url


@dataclass
class RepoState:
    is_valid_repo: bool
    branch: str = ""
    detached_head: bool = False
    unborn_branch: bool = False
    remotes: List[str] = None  # type: ignore[assignment]
    remote_url: str = ""
    upstream: str = ""
    ahead: int = 0
    behind: int = 0
    staged_count: int = 0
    unstaged_count: int = 0
    untracked_count: int = 0

    def __post_init__(self) -> None:
        if self.remotes is None:
            self.remotes = []


def _git(git_exe: str, repo_dir: Path, args: List[str], timeout: int = 15) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            [git_exe, *args],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def is_valid_github_or_git_url(url: str) -> bool:
    u = url.strip()
    return (
        u.startswith("https://")
        or u.startswith("http://")
        or u.startswith("git@")
        or u.startswith("ssh://")
    )


def inspect_repository(git_exe: str, repo_dir: Path, remote_name: str = "origin") -> RepoState:
    rc, out, _ = _git(git_exe, repo_dir, ["rev-parse", "--is-inside-work-tree"])
    if rc != 0 or out.lower() != "true":
        return RepoState(is_valid_repo=False)

    state = RepoState(is_valid_repo=True)

    # Branch / Detached HEAD / Unborn
    rc_b, branch_out, _ = _git(git_exe, repo_dir, ["symbolic-ref", "--short", "HEAD"])
    rc_h, _, _ = _git(git_exe, repo_dir, ["rev-parse", "--verify", "HEAD"])
    if rc_b != 0:
        if rc_h == 0:
            state.detached_head = True
        else:
            state.branch = "HEAD"
            state.unborn_branch = True
    else:
        state.branch = branch_out
        state.unborn_branch = rc_h != 0

    # Remotes
    rc_r, rem_out, _ = _git(git_exe, repo_dir, ["remote"])
    if rc_r == 0 and rem_out:
        state.remotes = [r.strip() for r in rem_out.splitlines() if r.strip()]
    rc_u, url_out, _ = _git(git_exe, repo_dir, ["remote", "get-url", remote_name])
    if rc_u == 0:
        state.remote_url = sanitize_url(url_out)

    # Upstream & ahead/behind
    rc_up, up_out, _ = _git(git_exe, repo_dir, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    if rc_up == 0 and up_out:
        state.upstream = up_out
        rc_ab, ab_out, _ = _git(git_exe, repo_dir, ["rev-list", "--left-right", "--count", f"{up_out}...HEAD"])
        if rc_ab == 0 and "\t" in ab_out:
            left, right = ab_out.split("\t", 1)
            state.behind = int(left) if left.isdigit() else 0
            state.ahead = int(right) if right.isdigit() else 0

    # Working tree counts
    rc_st, st_out, _ = _git(git_exe, repo_dir, ["status", "--porcelain"])
    if rc_st == 0 and st_out:
        for line in st_out.splitlines():
            if len(line) < 2:
                continue
            x, y = line[0], line[1]
            if x == "?" and y == "?":
                state.untracked_count += 1
            else:
                if x not in (" ", "?"):
                    state.staged_count += 1
                if y not in (" ", "?"):
                    state.unstaged_count += 1

    return state


def setup_repository_interactive(
    git_exe: str,
    repo_dir: Path,
    remote_name: str,
    default_branch: str,
    logger: AxionLogger,
    input_fn: Callable[[str], str] = input,
) -> Optional[Path]:
    """Prompt user to initialize, connect, or clone when repo_dir is not a Git repository."""
    print("\n  Current directory is not a Git repository.")
    print("    [1] Initialize a new Git repository here")
    print("    [2] Initialize here and connect an existing GitHub repository URL")
    print("    [3] Clone an existing GitHub repository into a folder")
    print("    [4] Cancel")
    choice = input_fn("  Choose an option [2]: ").strip() or "2"

    if choice == "4":
        return None

    if choice in ("1", "2"):
        rc, _, err = _git(git_exe, repo_dir, ["init", "-b", default_branch])
        if rc != 0:
            logger.error(f"git init failed: {err}")
            return None
        logger.ok(f"Initialized Git repository on branch '{default_branch}'.")
        if choice == "2":
            url = input_fn("  Enter GitHub repository URL: ").strip()
            if not is_valid_github_or_git_url(url):
                logger.error("Invalid repository URL.")
                return None
            rc2, _, err2 = _git(git_exe, repo_dir, ["remote", "add", remote_name, url])
            if rc2 != 0:
                logger.error(f"Failed to add remote '{remote_name}': {err2}")
                return None
            logger.ok(f"Added remote '{remote_name}': {sanitize_url(url)}")
        return repo_dir

    if choice == "3":
        url = input_fn("  Enter GitHub repository URL to clone: ").strip()
        if not is_valid_github_or_git_url(url):
            logger.error("Invalid repository URL.")
            return None
        dest_str = input_fn("  Enter destination folder path: ").strip()
        if not dest_str:
            logger.error("Destination path cannot be empty.")
            return None
        dest = Path(dest_str).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run([git_exe, "clone", url, str(dest)], timeout=120)
        if proc.returncode != 0:
            logger.error("git clone failed.")
            return None
        logger.ok(f"Cloned repository to {dest}")
        return dest

    return None
