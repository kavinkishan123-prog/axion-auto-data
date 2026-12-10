"""Safe post-execution Git commit and push synchronization workflow."""

from __future__ import annotations

import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Tuple

from . import (
    EXIT_INVALID_BRANCH,
    EXIT_PUSH_REJECTED,
    EXIT_REMOTE_UNAVAILABLE,
    EXIT_SECURITY_FAILED,
    EXIT_SUCCESS,
    EXIT_USER_CANCELLED,
)
from .commit_intelligence import build_change_groups
from .diagnostics import report_git_failure
from .logger import AxionLogger
from .repository import inspect_repository
from .security import filter_safe_files


def _git_run(git_exe: str, repo_dir: Path, args: List[str], timeout: int = 60) -> Tuple[int, str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            [git_exe, *args],
            cwd=str(repo_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def _extract_changed_paths(porcelain_output: str) -> List[str]:
    paths: List[str] = []
    for line in porcelain_output.splitlines():
        if len(line) < 4:
            continue
        raw = line[3:].strip()
        if " -> " in raw:
            raw = raw.split(" -> ", 1)[1].strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        if raw:
            paths.append(raw)
    return paths


def build_commit_message(prefix: str, files: List[str]) -> str:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    if len(files) == 1:
        return f"{prefix}: update {files[0]} ({ts})"
    preview = ", ".join(Path(f).name for f in files[:3])
    if len(files) > 3:
        preview += f", +{len(files) - 3} more"
    return f"{prefix}: update {len(files)} files [{preview}] ({ts})"


def synchronize_repository(
    git_exe: str,
    repo_dir: Path,
    remote_name: str,
    commit_prefix: str,
    auto_commit: bool,
    auto_push: bool,
    logger: AxionLogger,
    commit_template: str = "{type}: {summary}",
    group_commits: bool = True,
    interactive: bool = False,
    input_fn: Callable[[str], str] = input,
) -> int:
    """Stage safe changes in logical groups, commit if needed, push without --force, and verify sync."""
    state = inspect_repository(git_exe, repo_dir, remote_name=remote_name)
    if state.detached_head:
        logger.error("Cannot synchronize while in DETACHED HEAD state.")
        return EXIT_INVALID_BRANCH
    if not state.remote_url:
        logger.error(f"Remote '{remote_name}' is not configured.")
        return EXIT_REMOTE_UNAVAILABLE

    # 1. Inspect working tree & filter sensitive files
    rc_st, st_out, err_st = _git_run(git_exe, repo_dir, ["status", "--porcelain"])
    if rc_st != 0:
        return report_git_failure(logger, err_st, "Git status")

    if st_out and auto_commit:
        candidates = _extract_changed_paths(st_out)
        safe_files, blocked_files = filter_safe_files(repo_dir, candidates)
        if blocked_files:
            logger.warn(
                "Skipped sensitive file(s) from automatic staging: " + ", ".join(blocked_files)
            )
            logger.raw_log("SECURITY", f"Blocked sensitive files: {blocked_files}")

        if safe_files:
            groups = build_change_groups(
                git_exe,
                repo_dir,
                safe_files,
                template=commit_template,
                group_commits=group_commits,
            )
            if interactive and groups:
                print("\n  Planned commit(s):")
                for idx, grp in enumerate(groups, 1):
                    print(f"    [{idx}] {grp.message} ({len(grp.files)} file(s))")
                ans = input_fn("  Proceed with commit(s)? [Y/n]: ").strip().lower()
                if ans in ("n", "no"):
                    logger.warn("Commit cancelled by user.")
                    return EXIT_USER_CANCELLED

            for grp in groups:
                rc_add, _, err_add = _git_run(git_exe, repo_dir, ["add", "--", *grp.files])
                if rc_add != 0:
                    return report_git_failure(logger, err_add, "Git add")

                rc_diff, _, _ = _git_run(git_exe, repo_dir, ["diff", "--cached", "--quiet"])
                if rc_diff != 0:
                    rc_cm, _, err_cm = _git_run(git_exe, repo_dir, ["commit", "-m", grp.message])
                    if rc_cm != 0:
                        return report_git_failure(logger, err_cm, "Git commit")
                    logger.ok(f"Committed ({len(grp.files)} file(s)): {grp.message}")
                else:
                    logger.info(f"No staged changes for group '{grp.group_key}'.")
        elif blocked_files:
            logger.error("Only sensitive files were modified; aborting automatic commit.")
            return EXIT_SECURITY_FAILED
    elif not st_out:
        logger.info("Working tree is clean; nothing new to commit.")

    # 2. Re-inspect branch & remote state before pushing
    state = inspect_repository(git_exe, repo_dir, remote_name=remote_name)
    if state.unborn_branch:
        logger.info(f"Branch '{state.branch}' has no commits yet; skipping push.")
        return EXIT_SUCCESS

    if not auto_push:
        logger.info("AUTO_PUSH is disabled; skipping push.")
        return EXIT_SUCCESS

    if state.behind > 0:
        logger.error(
            f"Remote '{state.upstream}' has diverged ({state.behind} commit(s) ahead of local). "
            "Stopping to avoid overwriting remote history."
        )
        print(f"  [FIX] Run: git pull --rebase {remote_name} {state.branch}")
        return EXIT_PUSH_REJECTED

    if not state.upstream:
        _git_run(git_exe, repo_dir, ["fetch", remote_name], timeout=30)
        rem_ref = f"{remote_name}/{state.branch}"
        rc_rem, _, _ = _git_run(git_exe, repo_dir, ["rev-parse", "--verify", rem_ref])
        if rc_rem == 0:
            _git_run(
                git_exe,
                repo_dir,
                ["merge", rem_ref, "--allow-unrelated-histories", "-X", "ours", "--no-edit"],
                timeout=30,
            )
            _git_run(git_exe, repo_dir, ["branch", "-u", rem_ref, state.branch])
        logger.info(f"Pushing '{state.branch}' and setting upstream to {remote_name}/{state.branch}...")
        rc_p, _, err_p = _git_run(git_exe, repo_dir, ["push", "-u", remote_name, state.branch], timeout=120)
        if rc_p != 0:
            return report_git_failure(logger, err_p, "Git push")
        logger.ok(f"Pushed and set upstream to {remote_name}/{state.branch}.")
    elif state.ahead > 0:
        logger.info(f"Pushing {state.ahead} commit(s) to {remote_name}/{state.branch}...")
        rc_p, _, err_p = _git_run(git_exe, repo_dir, ["push", remote_name, state.branch], timeout=120)
        if rc_p != 0:
            return report_git_failure(logger, err_p, "Git push")
        logger.ok(f"Pushed {state.ahead} commit(s) to {remote_name}/{state.branch}.")
    else:
        logger.ok(f"Branch '{state.branch}' is already synchronized with {state.upstream}.")

    # 3. Verify final sync state
    post = inspect_repository(git_exe, repo_dir, remote_name=remote_name)
    if post.ahead == 0 and post.upstream:
        logger.ok("Remote synchronization verified.")
    return EXIT_SUCCESS
