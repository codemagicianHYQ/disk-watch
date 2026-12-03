# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from pathlib import Path


def _app_dir() -> Path:
    # PyInstaller 打包后：数据放在 exe 同级目录
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = _app_dir()
DATA_DIR = APP_DIR / "data"
DB_PATH = DATA_DIR / "disk_watch.sqlite3"
CONFIG_PATH = DATA_DIR / "config.json"

# 默认监控根目录（可在界面改）
DEFAULT_ROOTS = ["D:\\"]

# 跳过的高噪声 / 系统目录名（匹配任意层级）
SKIP_DIR_NAMES = {
    "$recycle.bin",
    "system volume information",
    "config.msi",
    "windowsapps",
    "wpsystem",
    ".tmp",
    "__pycache__",
    ".pytest_cache",
}

# 跳过的扩展名（临时/锁文件噪音）
SKIP_SUFFIXES = {
    ".tmp",
    ".temp",
    ".partial",
    ".crdownload",
    ".download",
    ".lock",
    ".swp",
}

DEFAULT_CONFIG = {
    "roots": DEFAULT_ROOTS,
    "skip_dir_names": sorted(SKIP_DIR_NAMES),
    "skip_suffixes": sorted(SKIP_SUFFIXES),
    "min_event_bytes": 0,  # 实时事件：小于该字节的修改可忽略（0=全记）
    "snapshot_max_depth": 3,  # 快照只统计到第 N 层目录，避免太慢
}


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_data_dir()
    if not CONFIG_PATH.is_file():
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_CONFIG)
    out = dict(DEFAULT_CONFIG)
    out.update(data or {})
    return out


def save_config(cfg: dict) -> None:
    ensure_data_dir()
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def should_skip_path(path: Path, cfg: dict | None = None) -> bool:
    cfg = cfg or load_config()
    skip_dirs = {str(x).lower() for x in cfg.get("skip_dir_names", SKIP_DIR_NAMES)}
    skip_suf = {str(x).lower() for x in cfg.get("skip_suffixes", SKIP_SUFFIXES)}
    try:
        parts = [p.lower() for p in path.parts]
    except Exception:
        return True
    for part in parts:
        if part in skip_dirs:
            return True
    name = path.name.lower()
    for suf in skip_suf:
        if name.endswith(suf):
            return True
    return False
