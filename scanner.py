# -*- coding: utf-8 -*-
"""目录体积快照：回答「空间被谁吃了」。"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from config import load_config, should_skip_path
from disk_db import add_drive_stat, add_snapshot_dirs, create_snapshot, fmt_bytes


def drive_usage(drive: str) -> tuple[int, int, int]:
    usage = shutil.disk_usage(drive)
    return int(usage.total), int(usage.used), int(usage.free)


def record_drive(drive: str) -> dict:
    total, used, free = drive_usage(drive)
    letter = drive[:2].upper() if len(drive) >= 2 else drive.upper()
    add_drive_stat(letter, total, used, free)
    return {
        "drive": letter,
        "total": total,
        "used": used,
        "free": free,
        "total_h": fmt_bytes(total),
        "used_h": fmt_bytes(used),
        "free_h": fmt_bytes(free),
    }


def _dir_size(path: Path, cfg: dict) -> tuple[int, int]:
    total = 0
    count = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    p = Path(entry.path)
                    if should_skip_path(p, cfg):
                        continue
                    if entry.is_symlink():
                        continue
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                        count += 1
                    elif entry.is_dir(follow_symlinks=False):
                        s, c = _dir_size(p, cfg)
                        total += s
                        count += c
                except (OSError, PermissionError):
                    continue
    except (OSError, PermissionError):
        return 0, 0
    return total, count


def snapshot_tree(root: str | Path, *, max_depth: int | None = None, note: str = "") -> dict:
    """
    对 root 做分层体积快照。
    depth=0 是 root 本身；depth=1 是一级子目录……
    """
    cfg = load_config()
    if max_depth is None:
        max_depth = int(cfg.get("snapshot_max_depth", 3))
    root_p = Path(root)
    if not root_p.exists():
        raise FileNotFoundError(root)

    snap_id = create_snapshot(str(root_p), note=note)
    rows: list[tuple[str, int, int, int]] = []

    def walk(cur: Path, depth: int) -> tuple[int, int]:
        if should_skip_path(cur, cfg):
            return 0, 0
        total = 0
        count = 0
        children: list[Path] = []
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        p = Path(entry.path)
                        if should_skip_path(p, cfg):
                            continue
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            count += 1
                        elif entry.is_dir(follow_symlinks=False):
                            children.append(p)
                    except (OSError, PermissionError):
                        continue
        except (OSError, PermissionError):
            return 0, 0

        for child in children:
            if depth < max_depth:
                s, c = walk(child, depth + 1)
            else:
                s, c = _dir_size(child, cfg)
                # 叶子层也记一条，方便对比
                rows.append((str(child), depth + 1, s, c))
            total += s
            count += c

        rows.append((str(cur), depth, total, count))
        return total, count

    total, count = walk(root_p, 0)
    # walk 已写入各层；去重以 path 为准（叶子可能重复写入时用最后值）
    uniq: dict[str, tuple[str, int, int, int]] = {}
    for path, depth, size, files in rows:
        uniq[path] = (path, depth, size, files)
    add_snapshot_dirs(snap_id, list(uniq.values()))

    # 顺带记盘符空间
    drive = root_p.drive or str(root_p)[:2]
    if drive:
        record_drive(drive + "\\")

    return {
        "snapshot_id": snap_id,
        "root": str(root_p),
        "total_bytes": total,
        "file_count": count,
        "dirs": len(uniq),
        "total_h": fmt_bytes(total),
    }
