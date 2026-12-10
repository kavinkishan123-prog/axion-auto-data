"""Timestamped, credential-redacting logger with automatic log rotation."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from .security import sanitize_text

# Enable ANSI escape sequences on Windows 10/11 consoles where supported
if sys.platform == "win32":
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    GRAY = "\033[90m"


class AxionLogger:
    """Logs sanitized messages to console and a rotating log directory."""

    def __init__(self, logs_dir: Path, max_files: int = 20, color: bool = True) -> None:
        self.logs_dir = Path(logs_dir)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.max_files = max(1, max_files)
        self.color = color and sys.stdout.isatty()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_file = self.logs_dir / f"axion_{ts}.log"
        self._rotate_logs()
        self._write_file(
            "============================================================================\n"
            f"AXION Git Automation System | Started: {datetime.now().isoformat()}\n"
            "============================================================================"
        )

    def _rotate_logs(self) -> None:
        try:
            logs = sorted(
                self.logs_dir.glob("axion_*.log"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in logs[self.max_files - 1 :]:
                old.unlink(missing_ok=True)
        except OSError:
            pass

    def _write_file(self, line: str) -> None:
        safe = sanitize_text(line)
        try:
            with self.log_file.open("a", encoding="utf-8") as fh:
                fh.write(safe + "\n")
        except OSError:
            pass

    def _fmt(self, text: str, ansi: str) -> str:
        if self.color:
            return f"{ansi}{text}{Colors.RESET}"
        return text

    def info(self, msg: str) -> None:
        safe = sanitize_text(msg)
        self._write_file(f"[INFO] {safe}")
        print(f"  {self._fmt('[INFO]', Colors.GRAY)} {safe}")

    def ok(self, msg: str) -> None:
        safe = sanitize_text(msg)
        self._write_file(f"[ OK ] {safe}")
        print(f"  {self._fmt('[ OK ]', Colors.GREEN)} {safe}")

    def warn(self, msg: str) -> None:
        safe = sanitize_text(msg)
        self._write_file(f"[WARN] {safe}")
        print(f"  {self._fmt('[WARN]', Colors.YELLOW)} {safe}")

    def error(self, msg: str) -> None:
        safe = sanitize_text(msg)
        self._write_file(f"[ERR ] {safe}")
        print(f"  {self._fmt('[ERR ]', Colors.RED)} {safe}")

    def step(self, index: int, total: int, label: str, status: str) -> None:
        safe = sanitize_text(label)
        badge = f"[{status}]"
        if status in ("OK", "CONNECTED", "DONE"):
            colored_badge = self._fmt(badge, Colors.GREEN)
        elif status in ("RUNNING", "WAITING"):
            colored_badge = self._fmt(badge, Colors.CYAN)
        elif status in ("WARN", "SKIPPED"):
            colored_badge = self._fmt(badge, Colors.YELLOW)
        else:
            colored_badge = self._fmt(badge, Colors.RED)
        self._write_file(f"[{index:02d}/{total:02d}] {safe} [{status}]")
        print(f"  [{index:02d}/{total:02d}] {safe:<32} {colored_badge}")

    def raw_log(self, tag: str, msg: str) -> None:
        safe = sanitize_text(msg)
        self._write_file(f"[{tag}] {safe}")
