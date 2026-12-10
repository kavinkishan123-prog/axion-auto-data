"""Centralized Git error classification and user-friendly diagnostics."""

from __future__ import annotations

from typing import Tuple

from . import (
    EXIT_AUTH_FAILURE,
    EXIT_NETWORK_FAILURE,
    EXIT_PUSH_REJECTED,
    EXIT_REMOTE_UNAVAILABLE,
)
from .logger import AxionLogger
from .security import sanitize_text


def classify_git_error(stderr_text: str, context: str = "Git operation") -> Tuple[int, str, str]:
    """Classify Git stderr into (exit_code, summary_message, fix_hint)."""
    safe_err = sanitize_text(stderr_text or "")
    low = safe_err.lower()

    auth_markers = (
        "authentication failed",
        "permission denied",
        "could not read username",
        "403",
        "401",
        "invalid username or token",
        "logon failed",
        "publickey",
    )
    if any(m in low for m in auth_markers):
        return (
            EXIT_AUTH_FAILURE,
            f"{context} failed due to GitHub authentication error.",
            "Re-authenticate with HTTPS (Git Credential Manager) or verify SSH (ssh -T git@github.com).",
        )

    net_markers = (
        "could not resolve host",
        "unable to access",
        "failed to connect",
        "connection timed out",
        "network is unreachable",
        "name or service not known",
    )
    if any(m in low for m in net_markers):
        return (
            EXIT_NETWORK_FAILURE,
            f"{context} failed due to a network connectivity error.",
            "Check your internet connection, DNS, VPN, or proxy settings.",
        )

    if "repository not found" in low or "does not appear to be a git repository" in low:
        return (
            EXIT_REMOTE_UNAVAILABLE,
            f"{context} failed: remote repository not found or inaccessible.",
            "Verify the repository URL exists on GitHub and your account has access.",
        )

    push_markers = (
        "non-fast-forward",
        "rejected",
        "fetch first",
        "failed to push",
        "updates were rejected",
    )
    if any(m in low for m in push_markers):
        return (
            EXIT_PUSH_REJECTED,
            f"{context} was rejected because the remote branch has diverged.",
            "Integrate remote changes safely without force-pushing: git pull --rebase origin <branch>",
        )

    return (
        EXIT_PUSH_REJECTED,
        f"{context} failed: {safe_err.splitlines()[0] if safe_err.splitlines() else 'Unknown Git error'}",
        "Review the log file in logs/ for full diagnostic details.",
    )


def report_git_failure(logger: AxionLogger, stderr_text: str, context: str = "Git operation") -> int:
    """Log original sanitized stderr, report classified error + fix, and return exit code."""
    for line in (stderr_text or "").splitlines():
        if line.strip():
            logger.raw_log("GIT-ERR", line)
    code, msg, hint = classify_git_error(stderr_text, context)
    logger.error(msg)
    if stderr_text and stderr_text.strip():
        print(f"  [DETAIL] {sanitize_text(stderr_text.strip())}")
    print(f"  [FIX]    {hint}")
    return code
