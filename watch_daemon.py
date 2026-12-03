# -*- coding: utf-8 -*-
"""后台实时监控进程：独立跑，界面只读库。"""
from __future__ import annotations

import atexit
import logging
import os
import sys
import time
from pathlib import Path

from config import DATA_DIR, ensure_data_dir, load_config
from disk_db import init_db
from watcher import WatchService

PID_FILE = DATA_DIR / "watch_daemon.pid"
LOG_FILE = DATA_DIR / "watch_daemon.log"


def _write_pid() -> None:
    ensure_data_dir()
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")


def _clear_pid() -> None:
    try:
        if PID_FILE.is_file():
            PID_FILE.unlink()
    except OSError:
        pass


def is_daemon_running() -> bool:
    if not PID_FILE.is_file():
        return False
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
    except ValueError:
        return False
    try:
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    except Exception:
        # fallback: assume running if pid file exists on non-windows oddity
        return False


def stop_daemon() -> bool:
    if not PID_FILE.is_file():
        return False
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
    except ValueError:
        _clear_pid()
        return False
    try:
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(1, False, pid)  # PROCESS_TERMINATE
        if not handle:
            _clear_pid()
            return False
        ctypes.windll.kernel32.TerminateProcess(handle, 0)
        ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        return False
    finally:
        _clear_pid()
    return True


def main() -> None:
    ensure_data_dir()
    init_db()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    cfg = load_config()
    roots = list(cfg.get("roots") or ["D:\\"])
    svc = WatchService(roots)
    _write_pid()
    atexit.register(_clear_pid)
    atexit.register(svc.stop)
    svc.start()
    logging.info("daemon started pid=%s roots=%s", os.getpid(), roots)
    while True:
        time.sleep(2)
        if not svc.running:
            logging.error("observer died, exiting")
            break


if __name__ == "__main__":
    main()
