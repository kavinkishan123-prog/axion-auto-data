"""Sensitive file detection and secret redaction utilities."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterable, List, Tuple

SENSITIVE_EXACT_NAMES = {
    ".env",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
    "token.txt",
    ".npmrc",
    ".pypirc",
    ".netrc",
}

SENSITIVE_EXTENSIONS = {
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".ppk",
    ".jks",
    ".keystore",
}

SENSITIVE_PREFIXES = (".env.",)

SECRET_PATTERNS = [
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"gho_[A-Za-z0-9]{20,}"),
    re.compile(r"ghu_[A-Za-z0-9]{20,}"),
    re.compile(r"ghs_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

URL_CRED_PATTERN = re.compile(r"(https?://)([^/@\s]+)@")


def sanitize_text(text: str) -> str:
    """Redact credentials, tokens, and private key blocks from text."""
    if not text:
        return text
    cleaned = URL_CRED_PATTERN.sub(r"\1***@", text)
    for pattern in SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def sanitize_url(url: str) -> str:
    """Strip embedded user/token info from a Git remote URL."""
    if not url:
        return ""
    return URL_CRED_PATTERN.sub(r"\1***@", url.strip())


def is_sensitive_filename(rel_path: str) -> bool:
    """Return True if a file path matches known sensitive filenames or extensions."""
    norm = rel_path.replace("\\", "/").strip()
    name = os.path.basename(norm).lower()
    if name in SENSITIVE_EXACT_NAMES:
        return True
    if any(name.startswith(pref) for pref in SENSITIVE_PREFIXES):
        return True
    _, ext = os.path.splitext(name)
    if ext in SENSITIVE_EXTENSIONS:
        return True
    if "secret" in name or "credential" in name or "private_key" in name:
        return True
    return False


def file_contains_secrets(file_path: Path, max_bytes: int = 131072) -> bool:
    """Scan a text file (up to max_bytes) for known secret token patterns."""
    try:
        if not file_path.is_file():
            return False
        raw = file_path.read_bytes()[:max_bytes]
        text = raw.decode("utf-8", errors="ignore")
        return any(p.search(text) for p in SECRET_PATTERNS)
    except OSError:
        return False


def filter_safe_files(repo_root: Path, rel_paths: Iterable[str]) -> Tuple[List[str], List[str]]:
    """Partition candidate relative paths into (safe_files, blocked_files)."""
    safe: List[str] = []
    blocked: List[str] = []
    for rel in rel_paths:
        if is_sensitive_filename(rel):
            blocked.append(rel)
            continue
        full = repo_root / rel
        if full.exists() and file_contains_secrets(full):
            blocked.append(rel)
            continue
        safe.append(rel)
    return safe, blocked
