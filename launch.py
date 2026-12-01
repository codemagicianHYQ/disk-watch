# -*- coding: utf-8 -*-
"""启动后台监控 + Streamlit 界面，并自动打开浏览器。"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import traceback
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ERR_FILE = DATA / "launch_error.txt"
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


def start_daemon() -> None:
    from watch_daemon import is_daemon_running

    if is_daemon_running():
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
    subprocess.Popen(
        [sys.executable, str(ROOT / "watch_daemon.py")],
        cwd=str(ROOT),
        creationflags=flags,
        close_fds=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.6)


def start_streamlit() -> subprocess.Popen:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
    log_path = DATA / "streamlit.log"
    DATA.mkdir(parents=True, exist_ok=True)
    log_f = log_path.open("a", encoding="utf-8")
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
    return subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        creationflags=flags,
        stdout=log_f,
        stderr=subprocess.STDOUT,
        close_fds=True,
    )


def wait_port(timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open():
            return True
        time.sleep(0.35)
    return False


def main() -> int:
    os.chdir(ROOT)
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        from config import ensure_data_dir
        from db import init_db

        ensure_data_dir()
        init_db()
    except Exception as e:
        log_err(f"init failed: {e}\n{traceback.format_exc()}")
        return 1

    # 已有界面在跑：直接打开浏览器
    if port_open():
        webbrowser.open(URL)
        start_daemon()
        return 0

    try:
        start_daemon()
    except Exception as e:
        log_err(f"daemon failed: {e}\n{traceback.format_exc()}")

    try:
        proc = start_streamlit()
    except Exception as e:
        log_err(f"streamlit start failed: {e}\n{traceback.format_exc()}")
        return 1

    if not wait_port():
        # 进程可能秒退（端口冲突/依赖缺失）
        code = proc.poll()
        log_err(
            f"UI not ready on {URL}. streamlit exit={code}. "
            f"See data/streamlit.log. Try: pip install -r requirements.txt"
        )
        return 1

    webbrowser.open(URL)
    # 保持启动器存活可选：不阻塞，让 streamlit 子进程自己跑
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        log_err(f"fatal: {e}\n{traceback.format_exc()}")
        raise
