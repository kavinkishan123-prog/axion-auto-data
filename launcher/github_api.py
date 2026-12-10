"""GitHub REST API integration using Git Credential Manager OAuth (no stored tokens)."""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from typing import Dict, Optional, Tuple


def get_gcm_credentials(git_exe: str, timeout: int = 180) -> Tuple[Optional[str], Optional[str], str]:
    """Obtain (username, oauth_token, error) from Git Credential Manager in memory only."""
    payload = "protocol=https\nhost=github.com\n\n"
    try:
        proc = subprocess.run(
            [git_exe, "credential", "fill"],
            input=payload,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            return None, None, proc.stderr.strip() or "Git Credential Manager failed."
        username = None
        password = None
        for line in proc.stdout.splitlines():
            if line.startswith("username="):
                username = line.split("=", 1)[1].strip()
            elif line.startswith("password="):
                password = line.split("=", 1)[1].strip()
        if not password:
            return username, None, "No credential returned by Git Credential Manager."
        return username, password, ""
    except (OSError, subprocess.SubprocessError) as exc:
        return None, None, str(exc)


def _github_request(
    method: str,
    path: str,
    token: str,
    body: Optional[Dict[str, object]] = None,
    timeout: int = 20,
) -> Tuple[int, Dict[str, object], str]:
    url = f"https://api.github.com{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "ArizenTech-AXION-Launcher/2.0")
    if data is not None:
        req.add_header("Content-Type", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw else {}
            if isinstance(parsed, list):
                return resp.status, {"items": parsed}, ""
            return resp.status, parsed, ""
    except urllib.error.HTTPError as exc:
        raw_err = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(raw_err)
            msg = str(err_json.get("message", raw_err))
        except Exception:
            msg = raw_err or str(exc)
        return exc.code, {}, msg
    except urllib.error.URLError as exc:
        return 0, {}, str(exc.reason)


def fetch_github_user(token: str) -> Tuple[Optional[str], Optional[str], str]:
    """Return (login, email, error) for the authenticated GitHub account."""
    code, data, err = _github_request("GET", "/user", token)
    if code != 200:
        return None, None, err or f"GitHub API /user returned HTTP {code}"
    login = str(data.get("login") or "").strip() or None
    email = str(data.get("email") or "").strip() or None

    if not email:
        ec, edata, _ = _github_request("GET", "/user/emails", token)
        if ec == 200 and isinstance(edata.get("items"), list):
            items = edata["items"]
            primary = next((e for e in items if isinstance(e, dict) and e.get("primary") and e.get("verified")), None)
            any_verified = next((e for e in items if isinstance(e, dict) and e.get("verified")), None)
            chosen = primary or any_verified
            if chosen and chosen.get("email"):
                email = str(chosen["email"]).strip()

    if not email and login:
        email = f"{login}@users.noreply.github.com"

    return login, email, ""


def ensure_github_repo(
    token: str,
    owner: str,
    repo_name: str,
    private: bool = False,
) -> Tuple[Optional[str], bool, str]:
    """Ensure `owner/repo_name` exists on GitHub, creating it if missing.

    Returns (clone_url, created_now, error).
    """
    code, data, err = _github_request("GET", f"/repos/{owner}/{repo_name}", token)
    if code == 200:
        return str(data.get("clone_url") or f"https://github.com/{owner}/{repo_name}.git"), False, ""
    if code not in (404,):
        return None, False, err or f"GitHub API /repos returned HTTP {code}"

    c_code, c_data, c_err = _github_request(
        "POST",
        "/user/repos",
        token,
        body={"name": repo_name, "private": private, "auto_init": False},
    )
    if c_code in (200, 201):
        return str(c_data.get("clone_url") or f"https://github.com/{owner}/{repo_name}.git"), True, ""
    return None, False, c_err or f"Failed to create repository (HTTP {c_code})"
