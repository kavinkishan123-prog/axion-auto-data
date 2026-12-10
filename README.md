# AXION Git Automation System (`Graph-Greener-main`)

A portable, self-configuring Windows 10/11 GitHub automation launcher for `main.py`.  
**No GitHub Desktop required.** Double-click `run.bat` (or run `.\run.bat` in PowerShell) to check dependencies, authenticate with GitHub, configure your repository, execute `main.py`, and safely commit and push changes.

---

## Project Structure

```text
Graph-Greener-main/
├── main.py                  # Original Python Git automation script
├── run.bat                  # One-click Windows 10/11 bootstrapper
├── requirements.txt         # Zero external PyPI dependencies (Python 3.8+ stdlib)
├── README.md
├── launcher/                # Modular launcher, auth, security, and Git sync engine
├── config/
│   ├── launcher.cfg         # System & workflow settings
│   ├── user.cfg             # User preferences (branch, commit prefix, setup state)
│   └── repository.cfg       # Repository-specific remote & branch settings
├── logs/                    # Timestamped, credential-redacted rotating logs
└── tests/                   # Automated unit tests
```

---

## Quick Start (Zero-Configuration Setup)

1. **Download & Extract**: Download the project ZIP and extract it to any folder (spaces in folder names are supported).
2. **Prepare a GitHub Repository**: Have an existing GitHub repository ready (or create a new empty repository on <https://github.com/new>).
3. **Run `run.bat`**:
   - Double-click `run.bat` in File Explorer, **or**
   - In PowerShell: `.\run.bat`
4. **Automatic Dependency Installation**:
   - If **Python 3.8+** or **Git for Windows** is missing, `run.bat` offers to install them via Windows `winget` (or provides manual download links if `winget` is unavailable).
5. **First-Time Configuration Wizard**:
   - Enter your Git author name and email (saved locally to this repo, or globally if you approve).
   - Choose your authentication method:
     - **HTTPS (Recommended)**: Uses Git Credential Manager to open a browser OAuth sign-in window once and caches credentials securely in Windows Credential Manager. No passwords or tokens are ever stored in project files.
     - **SSH**: Detects existing keys or generates an Ed25519 key in `~/.ssh/`, displays the `.pub` key for GitHub (**Settings → SSH and GPG keys**), and verifies connectivity with `ssh -T git@github.com`.
   - Connect an existing repository, initialize a new one, or clone a repository if the folder is not yet a Git repo.
6. **Automation & Sync**:
   - `main.py` runs with any arguments forwarded from `run.bat`.
   - After `main.py` completes, AXION scans for sensitive files (`.env`, `.pem`, `.key`, private keys, tokens), stages safe changes, commits only when changes exist, and pushes without `--force`.

---

## Launcher Flags

| Flag | Description |
| :--- | :--- |
| `--setup` | Re-run the interactive first-time configuration wizard |
| `--switch-auth https\|ssh` | Switch between HTTPS (GCM) and SSH authentication |
| `--reset-config` | Back up `config/*.cfg` and restore defaults |
| `--check-only` | Validate environment, auth, and repo without running `main.py` |
| `--non-interactive` | Fail immediately instead of prompting (for scripts/CI) |
| `--axion-help` | Show launcher help |

Any other arguments are forwarded directly to `main.py`.

---

## Exit Codes

| Code | Meaning |
| :--- | :--- |
| `0` | Success |
| `10` | Git unavailable |
| `11` | Python 3.8+ unavailable |
| `12` | `main.py` or bootstrapper missing |
| `20` | Invalid Git repository |
| `21` | Git `user.name` / `user.email` missing |
| `22` | Invalid branch state (e.g., detached `HEAD`) |
| `23` | Remote `origin` unavailable |
| `24` | GitHub authentication failure |
| `25` | Network connectivity failure |
| `26` | Git push rejected / diverged branch |
| `30` | `main.py` execution failed |
| `31` | Dependency installation failed |
| `32` | Invalid configuration |
| `33` | Operation cancelled by user |
| `34` | Security validation failed (only sensitive files modified) |

---

## Troubleshooting

- **`run.bat` not recognized in PowerShell**: Use `.\run.bat` instead of `run.bat`.
- **Push rejected (`fetch first` / diverged branch)**: Never force-push. Run `git pull --rebase origin main` (or `git merge origin/main --allow-unrelated-histories` for unrelated histories), then re-run `.\run.bat`.
- **Authentication failed**: Run `.\run.bat --setup` or `.\run.bat --switch-auth https` to re-authenticate via Git Credential Manager.
- **Inspect logs**: Check the latest file in `logs/axion_*.log` for full sanitized diagnostics.

---

## Running Automated Tests

```powershell
python -m unittest discover -s tests -v
```
