from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import psutil


def terminate_antigravity() -> int:
    count = 0
    for proc in psutil.process_iter(["name"]):
        if proc.info.get("name") == "Antigravity.exe":
            try:
                proc.kill()
                count += 1
            except psutil.Error:
                continue
    return count


def find_antigravity_executable(custom_path: str | None = None) -> Path | None:
    if custom_path:
        candidate = Path(custom_path)
        if candidate.exists():
            return candidate

    if shutil.which("Antigravity.exe"):
        return Path(shutil.which("Antigravity.exe"))

    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        candidate = Path(local_appdata) / "Programs" / "Antigravity" / "Antigravity.exe"
        if candidate.exists():
            return candidate

    return None


def launch_antigravity(executable_path: Path | None) -> None:
    if not executable_path or not executable_path.exists():
        raise FileNotFoundError("未找到 Antigravity.exe 路径，请在设置中配置")
    subprocess.Popen([str(executable_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
