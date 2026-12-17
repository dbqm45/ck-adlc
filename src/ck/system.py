"""Wykrywanie systemu operacyjnego (plan, sekcja 6.1)."""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SystemInfo:
    os: str  # "linux" | "macos" | "windows"
    wsl: bool
    python: str
    machine: str

    def as_dict(self) -> dict:
        return {"os": self.os, "wsl": self.wsl, "python": self.python, "machine": self.machine}


def _is_wsl(proc_version: Path = Path("/proc/version")) -> bool:
    try:
        return "microsoft" in proc_version.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False


def normalize_os(sys_platform: str) -> str:
    """Mapuje sys.platform na jedną z trzech rodzin systemów."""
    if sys_platform.startswith("win") or sys_platform in ("cygwin", "msys"):
        return "windows"
    if sys_platform == "darwin":
        return "macos"
    return "linux"


def detect() -> SystemInfo:
    os_name = normalize_os(sys.platform)
    return SystemInfo(
        os=os_name,
        wsl=os_name == "linux" and _is_wsl(),
        python=platform.python_version(),
        machine=platform.machine().lower(),
    )
