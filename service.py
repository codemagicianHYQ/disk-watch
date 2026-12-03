# -*- coding: utf-8 -*-
"""后台服务：文件监控守护进程 + Streamlit UI 进程。"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ERR_FILE = DATA / "launch_error.txt"
STREAMLIT_PID = DATA / "streamlit.pid"
PORT = 8765
URL = f"http://127.0.0.1:{PORT}"


def log_err(msg: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with ERR_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")


def port_open(host: str = "127.0.0.1", port: int = PORT, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _no_window_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
    except Exception:
        return False
    return False


def _kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    try:
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(1, False, pid)
        if handle:
            ctypes.windll.kernel32.TerminateProcess(handle, 0)
            ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        pass


def start_daemon() -> None:
    from watch_daemon import is_daemon_running

    if is_daemon_running():
        return
    subprocess.Popen(
        [sys.executable, str(ROOT / "watch_daemon.py")],
        cwd=str(ROOT),
        creationflags=_no_window_flags(),
        close_fds=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.5)


def start_streamlit() -> subprocess.Popen | None:
    if port_open():
        return None
    DATA.mkdir(parents=True, exist_ok=True)
    log_f = (DATA / "streamlit.log").open("a", encoding="utf-8")
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(ROOT / "app.py"),
        "--server.headless=true",
        "--server.address=127.0.0.1",
        f"--server.port={PORT}",
        "--browser.gatherUsageStats=false",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        creationflags=_no_window_flags(),
        stdout=log_f,
        stderr=subprocess.STDOUT,
        close_fds=True,
    )
    STREAMLIT_PID.write_text(str(proc.pid), encoding="utf-8")
    return proc


def wait_port(timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open():
            return True
        time.sleep(0.3)
    return False


def stop_streamlit() -> None:
    pid = 0
    if STREAMLIT_PID.is_file():
        try:
            pid = int(STREAMLIT_PID.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = 0
    if pid and _pid_alive(pid):
        _kill_pid(pid)
    # 兜底：按命令行匹配
    try:
        import ctypes
        from ctypes import wintypes

        # 简单做法：taskkill 按窗口标题不可靠，改用 netstat 找端口占用
        out = subprocess.check_output(
            ["netstat", "-ano"],
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=_no_window_flags(),
        )
        for line in out.splitlines():
            if f":{PORT}" in line and "LISTENING" in line:
                parts = line.split()
                try:
                    _kill_pid(int(parts[-1]))
                except ValueError:
                    pass
    except Exception:
        pass
    try:
        if STREAMLIT_PID.is_file():
            STREAMLIT_PID.unlink()
    except OSError:
        pass


def ensure_backend() -> bool:
    """确保监控守护进程 + UI 服务就绪。"""
    os.chdir(ROOT)
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        from config import ensure_data_dir
        from disk_db import init_db

        ensure_data_dir()
        init_db()
    except Exception as e:
        log_err(f"init failed: {e}\n{traceback.format_exc()}")
        return False

    try:
        start_daemon()
    except Exception as e:
        log_err(f"daemon failed: {e}\n{traceback.format_exc()}")

    if port_open():
        return True

    try:
        proc = start_streamlit()
    except Exception as e:
        log_err(f"streamlit start failed: {e}\n{traceback.format_exc()}")
        return False

    if wait_port():
        return True

    code = proc.poll() if proc else None
    log_err(
        f"UI not ready on {URL}. streamlit exit={code}. "
        f"See data/streamlit.log"
    )
    return False
