"""Main AXION bootstrap orchestrator, first-time setup wizard, and CLI entry point."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import (
    APP_BRAND,
    APP_DEVELOPER,
    APP_NAME,
    APP_VERSION,
    EXIT_CONFIG_INVALID,
    EXIT_GIT_UNAVAILABLE,
    EXIT_IDENTITY_MISSING,
    EXIT_INSTALL_FAILED,
    EXIT_INVALID_BRANCH,
    EXIT_INVALID_REPO,
    EXIT_MAIN_MISSING,
    EXIT_PYTHON_FAILED,
    EXIT_PYTHON_UNAVAILABLE,
    EXIT_REMOTE_UNAVAILABLE,
    EXIT_SUCCESS,
    EXIT_USER_CANCELLED,
)
from .authentication import convert_remote_url, ensure_authentication
from .configuration import ConfigManager, LauncherConfig, RepositoryConfig, UserConfig
from .diagnostics import report_git_failure
from .environment import EnvironmentStatus, detect_environment
from .git_manager import synchronize_repository
from .github_api import ensure_github_repo, fetch_github_user, get_gcm_credentials
from .installer import ensure_git_installed
from .logger import AxionLogger
from .repository import inspect_repository, is_valid_github_or_git_url, setup_repository_interactive
from .security import sanitize_url


def _print_banner(env: EnvironmentStatus) -> None:
    print()
    print(f"  {APP_NAME} v{APP_VERSION} ({APP_BRAND} | {APP_DEVELOPER})")
    print(f"  OS: {env.os_name} ({env.arch}) | Python: {env.python_version}")
    print("  ------------------------------------------------------------------------")


def _print_status_summary(
    env: EnvironmentStatus,
    auth_connected: bool,
    repo_valid: bool,
    remote_ok: bool,
) -> None:
    print("  System Status:")
    print(f"    - Git                    : {'Installed (' + env.git_version + ')' if env.git_installed else 'Missing'}")
    print(f"    - Python                 : {'Installed (' + env.python_version + ')' if env.python_installed else 'Missing'}")
    print(f"    - Git Credential Manager : {'Installed (' + env.gcm_info + ')' if env.gcm_installed else 'Missing'}")
    print(f"    - GitHub Authentication  : {'Connected' if auth_connected else 'Not Connected'}")
    print(f"    - Repository             : {'Valid' if repo_valid else 'Not Initialized'}")
    print(f"    - Remote                 : {'Configured' if remote_ok else 'Missing'}")
    print()


def _get_repo_identity(git_exe: str, repo_dir: Path) -> Tuple[str, str]:
    """Read effective Git user.name and user.email inside repo_dir."""
    name_p = subprocess.run([git_exe, "config", "user.name"], cwd=str(repo_dir), capture_output=True, text=True)
    email_p = subprocess.run([git_exe, "config", "user.email"], cwd=str(repo_dir), capture_output=True, text=True)
    return name_p.stdout.strip(), email_p.stdout.strip()


def ensure_repo_git_identity(
    git_exe: str,
    repo_dir: Path,
    logger: AxionLogger,
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
) -> Optional[Tuple[str, str]]:
    """Verify Git user.name and user.email exist in repo_dir, prompting if interactive."""
    name, email = _get_repo_identity(git_exe, repo_dir)
    if name and email:
        return name, email

    if not interactive:
        logger.error("Git user.name or user.email is not configured in this repository.")
        print('  [FIX] Run: git config --global user.name "Your Name"')
        print('             git config --global user.email "you@example.com"')
        return None

    logger.warn("Git author identity is not configured for this repository.")
    while not name:
        name = input_fn("  Git author name (required): ").strip()
    while not email or "@" not in email:
        email = input_fn("  Valid Git author email (required): ").strip()

    scope_ans = input_fn("  Save Git identity globally (~/.gitconfig)? [y/N]: ").strip().lower()
    use_global = scope_ans in ("y", "yes")
    if not _set_git_identity(git_exe, repo_dir, name, email, use_global=use_global, logger=logger):
        return None
    return name, email


def _set_git_identity(
    git_exe: str,
    repo_dir: Path,
    name: str,
    email: str,
    use_global: bool,
    logger: AxionLogger,
) -> bool:
    scope = "--global" if use_global else "--local"
    for key, val in (("user.name", name), ("user.email", email)):
        proc = subprocess.run([git_exe, "config", scope, key, val], cwd=str(repo_dir), capture_output=True, text=True)
        if proc.returncode != 0:
            logger.error(f"Failed setting git {key} ({scope}): {proc.stderr.strip()}")
            return False
    logger.ok(f"Configured Git identity ({scope}): {name} ({email})")
    return True


def run_first_time_wizard(
    git_exe: str,
    repo_dir: Path,
    env: EnvironmentStatus,
    launcher_cfg: LauncherConfig,
    user_cfg: UserConfig,
    repo_cfg: RepositoryConfig,
    logger: AxionLogger,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Interactive first-time configuration wizard. Returns False if cancelled."""
    print("\n  === AXION First-Time Configuration Wizard ===")
    try:
        default_name = env.git_user_name or ""
        name = input_fn(f"  Git author name [{default_name}]: ").strip() or default_name
        while not name:
            name = input_fn("  Git author name (required): ").strip()

        default_email = env.git_user_email or ""
        email = input_fn(f"  Git author email [{default_email}]: ").strip() or default_email
        while not email or "@" not in email:
            email = input_fn("  Valid Git author email (required): ").strip()

        scope_ans = input_fn("  Save Git identity globally (~/.gitconfig)? [y/N]: ").strip().lower()
        use_global = scope_ans in ("y", "yes")
        if use_global or (repo_dir / ".git").exists():
            _set_git_identity(git_exe, repo_dir, name, email, use_global=use_global, logger=logger)
        else:
            logger.info("Repository not initialized yet; local Git identity will be configured after repository setup.")

        auth_choice = input_fn(
            f"  Authentication method: [1] HTTPS (Recommended) / [2] SSH [{ '1' if launcher_cfg.auth_method == 'https' else '2' }]: "
        ).strip()
        if auth_choice == "2":
            launcher_cfg.auth_method = "ssh"
        elif auth_choice == "1" or not auth_choice:
            launcher_cfg.auth_method = "https"

        branch = input_fn(f"  Default branch [{user_cfg.default_branch}]: ").strip() or user_cfg.default_branch
        user_cfg.default_branch = branch
        repo_cfg.target_branch = branch

        ac = input_fn(f"  Enable automatic commit after main.py? [{'Y/n' if launcher_cfg.auto_commit else 'y/N'}]: ").strip().lower()
        if ac in ("n", "no"):
            launcher_cfg.auto_commit = False
        elif ac in ("y", "yes"):
            launcher_cfg.auto_commit = True

        ap = input_fn(f"  Enable automatic push after commit? [{'Y/n' if launcher_cfg.auto_push else 'y/N'}]: ").strip().lower()
        if ap in ("n", "no"):
            launcher_cfg.auto_push = False
        elif ap in ("y", "yes"):
            launcher_cfg.auto_push = True

        va = input_fn(
            f"  Verify remote authentication before running? [{'Y/n' if launcher_cfg.verify_remote_auth else 'y/N'}]: "
        ).strip().lower()
        if va in ("n", "no"):
            launcher_cfg.verify_remote_auth = False
        elif va in ("y", "yes"):
            launcher_cfg.verify_remote_auth = True

        user_cfg.setup_completed = True
        return True
    except (KeyboardInterrupt, EOFError):
        logger.warn("Setup wizard cancelled by user.")
        return False


def parse_args(argv: List[str]) -> Tuple[argparse.Namespace, List[str]]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--yes", "-y", action="store_true")
    parser.add_argument("--manual", action="store_true")
    parser.add_argument("--count", type=int, default=0)
    parser.add_argument("--repo", default="")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--reset-config", action="store_true")
    parser.add_argument("--setup", action="store_true")
    parser.add_argument("--switch-auth", choices=["https", "ssh"])
    parser.add_argument("--axion-help", action="store_true")
    return parser.parse_known_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args, forwarded_args = parse_args(raw_argv)

    root_dir = Path(__file__).resolve().parent.parent
    config_dir = root_dir / "config"
    logs_dir = root_dir / "logs"
    main_py = root_dir / "main.py"

    if args.axion_help:
        print(
            f"{APP_NAME} v{APP_VERSION}\n"
            "Usage: run.bat [launcher flags] [args passed to main.py]\n"
            "  --setup            Re-run interactive configuration wizard\n"
            "  --switch-auth      Switch between 'https' and 'ssh'\n"
            "  --reset-config     Back up and reset config/*.cfg to defaults\n"
            "  --check-only       Validate environment, auth, and repo without running main.py\n"
            "  --non-interactive  Fail instead of prompting for user input\n"
        )
        return EXIT_SUCCESS

    # Load configuration
    cfg_mgr = ConfigManager(config_dir)
    try:
        if args.reset_config:
            launcher_cfg, user_cfg, repo_cfg = cfg_mgr.reset()
        else:
            launcher_cfg, user_cfg, repo_cfg = cfg_mgr.load_all()
    except ValueError as exc:
        print(f"  [ERR ] Invalid configuration: {exc}")
        return EXIT_CONFIG_INVALID

    logger = AxionLogger(logs_dir, max_files=launcher_cfg.max_log_files)
    interactive = not args.non_interactive and sys.stdin.isatty()

    # Step 1: Environment Detection & Auto-Install
    env = detect_environment((launcher_cfg.min_py_major, launcher_cfg.min_py_minor))
    _print_banner(env)
    logger.step(1, 6, "Checking environment", "RUNNING")

    if not env.python_installed:
        logger.step(1, 6, "Checking environment", "FAILED")
        logger.error(f"Python {launcher_cfg.min_py_major}.{launcher_cfg.min_py_minor}+ is required.")
        return EXIT_PYTHON_UNAVAILABLE

    git_exe = env.git_path
    if not git_exe:
        git_exe = ensure_git_installed(
            logger,
            winget_available=env.winget_available,
            auto_install=launcher_cfg.auto_install,
            interactive=interactive and args.manual,
        ) or ""
        if not git_exe:
            logger.step(1, 6, "Checking environment", "FAILED")
            return EXIT_INSTALL_FAILED if launcher_cfg.auto_install else EXIT_GIT_UNAVAILABLE
        env = detect_environment((launcher_cfg.min_py_major, launcher_cfg.min_py_minor))

    if not main_py.is_file():
        logger.step(1, 6, "Checking environment", "FAILED")
        logger.error(f"Missing application script: {main_py}")
        return EXIT_MAIN_MISSING

    logger.step(1, 6, "Checking environment", "OK")

    # Step 2: Configuration & First-Time Wizard
    logger.step(2, 6, "Checking dependencies & config", "RUNNING")
    if args.switch_auth:
        launcher_cfg.auth_method = args.switch_auth
        logger.info(f"Switched authentication method to {args.switch_auth.upper()}.")

    if args.setup and interactive:
        if not run_first_time_wizard(git_exe, root_dir, env, launcher_cfg, user_cfg, repo_cfg, logger):
            return EXIT_USER_CANCELLED
        cfg_mgr.save_all(launcher_cfg, user_cfg, repo_cfg)
        env = detect_environment((launcher_cfg.min_py_major, launcher_cfg.min_py_minor))

    logger.step(2, 6, "Checking dependencies & config", "OK")

    # Step 3: Automated Account, Repository Detection & Auto-Creation
    logger.step(3, 6, "Repository validation", "RUNNING")
    remote_name = repo_cfg.remote_name or launcher_cfg.default_remote
    repo_dir = root_dir
    state = inspect_repository(git_exe, repo_dir, remote_name=remote_name)

    if not state.is_valid_repo:
        if args.manual and interactive:
            chosen_dir = setup_repository_interactive(
                git_exe, repo_dir, remote_name, user_cfg.default_branch, logger
            )
            if not chosen_dir:
                return EXIT_USER_CANCELLED
            repo_dir = chosen_dir
        elif not interactive and args.non_interactive:
            logger.step(3, 6, "Repository validation", "FAILED")
            logger.error("Current directory is not a valid Git repository.")
            return EXIT_INVALID_REPO
        else:
            init_p = subprocess.run(
                [git_exe, "init", "-b", user_cfg.default_branch],
                cwd=str(repo_dir),
                capture_output=True,
                text=True,
            )
            if init_p.returncode != 0:
                logger.step(3, 6, "Repository validation", "FAILED")
                logger.error(f"git init failed: {init_p.stderr.strip()}")
                return EXIT_INVALID_REPO
            logger.ok(f"Initialized Git repository on branch '{user_cfg.default_branch}'.")
        state = inspect_repository(git_exe, repo_dir, remote_name=remote_name)

    if state.detached_head:
        logger.step(3, 6, "Repository validation", "FAILED")
        logger.error("Repository is in DETACHED HEAD state.")
        return EXIT_INVALID_BRANCH

    # Auto-configure GitHub account + auto-create remote repo if identity or origin is missing
    cur_name, cur_email = _get_repo_identity(git_exe, repo_dir)
    if (not cur_name or not cur_email or not state.remote_url) and launcher_cfg.auth_method == "https" and (interactive or args.repo):
        subprocess.run([git_exe, "config", "--global", "credential.helper", "manager"], capture_output=True)
        logger.info("Connecting GitHub account via Git Credential Manager...")
        gcm_user, token, gcm_err = get_gcm_credentials(git_exe)
        if not token:
            logger.step(3, 6, "Repository validation", "FAILED")
            return report_git_failure(logger, gcm_err, "GitHub account login")

        gh_login, gh_email, api_err = fetch_github_user(token)
        owner = gh_login or gcm_user or ""
        if not cur_name or not cur_email:
            final_name = cur_name or owner
            final_email = cur_email or gh_email or ""
            if final_name and final_email:
                _set_git_identity(git_exe, repo_dir, final_name, final_email, use_global=True, logger=logger)
                cur_name, cur_email = final_name, final_email
            elif api_err:
                logger.warn(f"Could not auto-fetch GitHub profile ({api_err}).")

        if not state.remote_url and owner:
            repo_name = args.repo.strip()
            if not repo_name and interactive:
                repo_name = input("  GitHub repository name [axion-auto-data]: ").strip() or "axion-auto-data"
            elif not repo_name:
                repo_name = "axion-auto-data"
            clone_url, created_now, repo_err = ensure_github_repo(token, owner, repo_name)
            if not clone_url:
                logger.step(3, 6, "Repository validation", "FAILED")
                logger.error(f"GitHub repository setup failed: {repo_err}")
                return EXIT_REMOTE_UNAVAILABLE
            subprocess.run([git_exe, "remote", "add", remote_name, clone_url], cwd=str(repo_dir), check=False)
            logger.ok(
                f"{'Created' if created_now else 'Connected'} GitHub repository: {clone_url}"
            )
            if not created_now:
                subprocess.run([git_exe, "fetch", remote_name], cwd=str(repo_dir), capture_output=True)
                rem_ref = f"{remote_name}/{user_cfg.default_branch}"
                has_rem = subprocess.run(
                    [git_exe, "rev-parse", "--verify", rem_ref],
                    cwd=str(repo_dir),
                    capture_output=True,
                ).returncode == 0
                if has_rem:
                    has_head = subprocess.run(
                        [git_exe, "rev-parse", "--verify", "HEAD"],
                        cwd=str(repo_dir),
                        capture_output=True,
                    ).returncode == 0
                    if not has_head:
                        subprocess.run(
                            [git_exe, "checkout", "-B", user_cfg.default_branch, rem_ref],
                            cwd=str(repo_dir),
                            capture_output=True,
                        )
                        logger.ok(f"Synced local branch with {rem_ref}.")
                    else:
                        subprocess.run(
                            [git_exe, "merge", rem_ref, "--allow-unrelated-histories", "-X", "ours", "--no-edit"],
                            cwd=str(repo_dir),
                            capture_output=True,
                        )
                        subprocess.run(
                            [git_exe, "branch", "-u", rem_ref, user_cfg.default_branch],
                            cwd=str(repo_dir),
                            capture_output=True,
                        )
                        logger.ok(f"Integrated existing {rem_ref} history.")
            state = inspect_repository(git_exe, repo_dir, remote_name=remote_name)

    if not state.remote_url:
        logger.step(3, 6, "Repository validation", "FAILED")
        logger.error(f"Git remote '{remote_name}' is not configured.")
        return EXIT_REMOTE_UNAVAILABLE

    # Ensure remote URL matches selected auth method if switching
    if args.switch_auth and state.remote_url:
        converted = convert_remote_url(state.remote_url, args.switch_auth)
        if converted != state.remote_url:
            subprocess.run([git_exe, "remote", "set-url", remote_name, converted], cwd=str(repo_dir), check=False)
            state = inspect_repository(git_exe, repo_dir, remote_name=remote_name)

    user_cfg.setup_completed = True
    repo_cfg.remote_url = sanitize_url(state.remote_url)
    cfg_mgr.save_all(launcher_cfg, user_cfg, repo_cfg)

    # Guarantee Git user.name and user.email are configured in repo_dir before auth/main.py
    identity = ensure_repo_git_identity(git_exe, repo_dir, logger, interactive=interactive)
    if not identity:
        logger.step(3, 6, "Repository validation", "FAILED")
        return EXIT_IDENTITY_MISSING
    env.git_user_name, env.git_user_email = identity

    logger.step(3, 6, "Repository validation", "OK")

    # Step 4: GitHub Authentication
    auth_connected = True
    if launcher_cfg.verify_remote_auth:
        logger.step(4, 6, "GitHub authentication", "RUNNING")
        ok_auth, auth_err = ensure_authentication(
            git_exe=git_exe,
            repo_dir=repo_dir,
            remote_name=remote_name,
            remote_url=state.remote_url,
            auth_method=launcher_cfg.auth_method,
            user_email=env.git_user_email,
            logger=logger,
            interactive=interactive,
        )
        if not ok_auth:
            logger.step(4, 6, "GitHub authentication", "FAILED")
            return report_git_failure(logger, auth_err, "GitHub authentication")
        logger.step(4, 6, "GitHub authentication", "CONNECTED")
    else:
        logger.step(4, 6, "GitHub authentication", "SKIPPED")

    _print_status_summary(env, auth_connected, state.is_valid_repo, bool(state.remote_url))

    if args.check_only:
        logger.ok("Check-only mode complete. Skipping main.py execution.")
        return EXIT_SUCCESS

    # Step 5: Execute main.py (preserving original behavior; only ask commit count in auto mode)
    logger.step(5, 6, "Running Python automation", "RUNNING")
    py_cmd = [sys.executable, str(main_py), *forwarded_args]
    logger.info(f"Launching main.py ({len(forwarded_args)} forwarded arg(s))...")
    try:
        auto_stdin: Optional[str] = None
        if args.count > 0:
            auto_stdin = f"{args.count}\n.\ndata.txt\n"
        elif interactive and not args.manual and not forwarded_args:
            cnt_raw = input("  Commit count [20]: ").strip() or "20"
            auto_stdin = f"{cnt_raw}\n.\ndata.txt\n"

        proc = subprocess.run(py_cmd, cwd=str(repo_dir), input=auto_stdin, text=True)
        if proc.returncode != 0:
            logger.step(5, 6, "Running Python automation", "FAILED")
            logger.error(f"main.py exited with code {proc.returncode}.")
            return EXIT_PYTHON_FAILED
    except KeyboardInterrupt:
        logger.warn("Execution interrupted by user.")
        return EXIT_USER_CANCELLED
    except OSError as exc:
        logger.step(5, 6, "Running Python automation", "FAILED")
        logger.error(f"Failed to launch main.py: {exc}")
        return EXIT_PYTHON_FAILED
    logger.step(5, 6, "Running Python automation", "OK")

    # Step 6: Synchronize Repository (no extra approval prompt unless --manual)
    logger.step(6, 6, "Synchronizing repository", "RUNNING")
    sync_rc = synchronize_repository(
        git_exe=git_exe,
        repo_dir=repo_dir,
        remote_name=remote_name,
        commit_prefix=user_cfg.commit_message_prefix,
        auto_commit=launcher_cfg.auto_commit,
        auto_push=launcher_cfg.auto_push,
        logger=logger,
        commit_template=user_cfg.commit_template,
        group_commits=user_cfg.group_commits,
        interactive=interactive and args.manual,
    )
    if sync_rc != EXIT_SUCCESS:
        logger.step(6, 6, "Synchronizing repository", "FAILED")
        return sync_rc
    logger.step(6, 6, "Synchronizing repository", "OK")

    logger.ok(f"All operations completed. Log: {logger.log_file}")
    return EXIT_SUCCESS


if __name__ == "__main__":
    sys.exit(main())
