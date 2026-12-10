"""Context-aware change grouping and conventional commit message generation."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple


@dataclass
class ChangeGroup:
    group_key: str
    commit_type: str
    scope: str
    files: List[str]
    message: str


def _classify_file_group(rel_path: str) -> Tuple[str, str, str]:
    """Return (group_key, default_type, scope) based on path and extension."""
    norm = rel_path.replace("\\", "/").strip()
    low = norm.lower()
    name = os.path.basename(low)
    _, ext = os.path.splitext(name)

    if low.startswith("tests/") or name.startswith("test_") or name.endswith("_test.py"):
        return "tests", "test", "tests"
    if ext in (".md", ".rst", ".txt") and ("readme" in name or low.startswith("docs/")):
        return "docs", "docs", "docs"
    if low.startswith("config/") or name in (".gitignore", "requirements.txt") or ext in (".cfg", ".ini", ".toml", ".yaml", ".yml", ".json"):
        return "config", "chore", "config"
    if low.startswith("launcher/") or name == "run.bat":
        return "launcher", "feat", "launcher"
    if ext == ".py":
        return "app", "feat", "app"
    return "data", "chore", "repo"


def _inspect_diff_intent(git_exe: str, repo_dir: Path, files: List[str], default_type: str) -> str:
    """Infer conventional commit type (feat/fix/perf/refactor/chore/docs/test) from actual diff."""
    if default_type in ("test", "docs", "chore"):
        return default_type

    try:
        proc = subprocess.run(
            [git_exe, "diff", "HEAD", "--", *files],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        diff_text = proc.stdout if proc.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        diff_text = ""

    if not diff_text:
        return default_type

    added_lines = [
        ln[1:].strip().lower()
        for ln in diff_text.splitlines()
        if ln.startswith("+") and not ln.startswith("+++")
    ]
    removed_lines = [
        ln[1:].strip().lower()
        for ln in diff_text.splitlines()
        if ln.startswith("-") and not ln.startswith("---")
    ]

    added_blob = "\n".join(added_lines)
    if any(k in added_blob for k in ("fix", "bug", "error", "except", "fallback", "handle missing", "retry")):
        return "fix"
    if any(k in added_blob for k in ("cache", "optimize", "timeout", "faster", "perf")):
        return "perf"
    if any(ln.startswith("def ") or ln.startswith("class ") for ln in added_lines):
        return "feat"
    if removed_lines and abs(len(added_lines) - len(removed_lines)) <= max(3, len(removed_lines) // 2):
        return "refactor"
    return default_type


def _summarize_files(group_key: str, files: List[str]) -> str:
    names = [os.path.basename(f) for f in files]
    if group_key == "docs":
        if any("readme" in n.lower() for n in names):
            return "update README documentation"
        return f"update documentation ({', '.join(names[:2])})"
    if group_key == "tests":
        return f"update test coverage ({', '.join(names[:2])})" if len(names) <= 2 else f"update test coverage across {len(names)} test files"
    if group_key == "config":
        return f"update configuration ({', '.join(names[:2])})" if len(names) <= 2 else f"update {len(names)} configuration files"
    if len(names) == 1:
        return f"update {names[0]}"
    preview = ", ".join(names[:2])
    if len(names) > 2:
        preview += f" and {len(names) - 2} more"
    return f"update {preview}"


def format_commit_message(template: str, commit_type: str, scope: str, summary: str) -> str:
    """Format a conventional commit message using the configured template."""
    tpl = (template or "{type}: {summary}").strip()
    try:
        msg = tpl.format(type=commit_type, scope=scope, summary=summary)
    except (KeyError, ValueError):
        msg = f"{commit_type}: {summary}"
    return " ".join(msg.splitlines()).strip()


def build_change_groups(
    git_exe: str,
    repo_dir: Path,
    safe_files: List[str],
    template: str = "{type}: {summary}",
    group_commits: bool = True,
) -> List[ChangeGroup]:
    """Group changed files logically and generate context-aware conventional commit messages."""
    if not safe_files:
        return []

    if not group_commits:
        ctype = _inspect_diff_intent(git_exe, repo_dir, safe_files, "chore")
        summary = _summarize_files("repo", safe_files)
        return [
            ChangeGroup(
                group_key="all",
                commit_type=ctype,
                scope="repo",
                files=list(safe_files),
                message=format_commit_message(template, ctype, "repo", summary),
            )
        ]

    buckets: Dict[str, Tuple[str, str, List[str]]] = {}
    for rel in safe_files:
        gkey, def_type, scope = _classify_file_group(rel)
        if gkey not in buckets:
            buckets[gkey] = (def_type, scope, [])
        buckets[gkey][2].append(rel)

    order = ("launcher", "app", "config", "tests", "docs", "data")
    groups: List[ChangeGroup] = []
    for key in order:
        if key not in buckets:
            continue
        def_type, scope, files = buckets[key]
        ctype = _inspect_diff_intent(git_exe, repo_dir, files, def_type)
        summary = _summarize_files(key, files)
        groups.append(
            ChangeGroup(
                group_key=key,
                commit_type=ctype,
                scope=scope,
                files=files,
                message=format_commit_message(template, ctype, scope, summary),
            )
        )
    return groups
