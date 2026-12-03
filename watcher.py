# -*- coding: utf-8 -*-
"""实时文件变更监控（Windows ReadDirectoryChanges）。"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from config import DATA_DIR, load_config, should_skip_path
from disk_db import add_drive_stat, add_event, init_db
from scanner import drive_usage

log = logging.getLogger("disk_watch")


def _file_size(path: Path) -> int | None:
    try:
        if path.is_file():
            return int(path.stat().st_size)
    except OSError:
        return None
    return None


class DiskEventHandler(FileSystemEventHandler):
    def __init__(self, cfg: dict | None = None) -> None:
        super().__init__()
        self.cfg = cfg or load_config()
        self.min_bytes = int(self.cfg.get("min_event_bytes") or 0)
        self._size_cache: dict[str, int] = {}
        self._lock = threading.Lock()
        self._last_drive_ts = 0.0

    def _maybe_drive(self, path: str) -> None:
        now = time.time()
        if now - self._last_drive_ts < 60:
            return
        self._last_drive_ts = now
        try:
            drive = Path(path).drive
            if not drive:
                return
            total, used, free = drive_usage(drive + "\\")
            add_drive_stat(drive, total, used, free)
        except OSError:
            pass

    def _is_self_data(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(DATA_DIR.resolve())
            return True
        except (OSError, ValueError):
            return False

    def _emit(
        self,
        action: str,
        path: str,
        *,
        is_dir: bool,
        size_bytes: int | None = None,
        size_delta: int | None = None,
        note: str | None = None,
    ) -> None:
        if self._is_self_data(Path(path)):
            return
        if size_bytes is not None and self.min_bytes > 0:
            if abs(size_bytes) < self.min_bytes and (
                size_delta is None or abs(size_delta) < self.min_bytes
            ):
                return
        if size_delta is not None and self.min_bytes > 0 and abs(size_delta) < self.min_bytes:
            if action == "modified":
                return
        add_event(
            action,
            path,
            is_dir=is_dir,
            size_bytes=size_bytes,
            size_delta=size_delta,
            note=note,
        )
        self._maybe_drive(path)

    def on_created(self, event: FileSystemEvent) -> None:
        path = Path(event.src_path)
        if self._is_self_data(path) or should_skip_path(path, self.cfg):
            return
        size = None if event.is_directory else _file_size(path)
        if size is not None:
            with self._lock:
                self._size_cache[str(path)] = size
        self._emit(
            "created",
            str(path),
            is_dir=bool(event.is_directory),
            size_bytes=size,
            size_delta=size,
        )

    def on_deleted(self, event: FileSystemEvent) -> None:
        path = Path(event.src_path)
        if self._is_self_data(path) or should_skip_path(path, self.cfg):
            return
        key = str(path)
        with self._lock:
            old = self._size_cache.pop(key, None)
        # 删除时只能用缓存大小；目录删除 size 未知
        delta = -old if old is not None else None
        self._emit(
            "deleted",
            key,
            is_dir=bool(event.is_directory),
            size_bytes=old,
            size_delta=delta,
        )

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        path = Path(event.src_path)
        if self._is_self_data(path) or should_skip_path(path, self.cfg):
            return
        key = str(path)
        new = _file_size(path)
        with self._lock:
            old = self._size_cache.get(key)
            if new is not None:
                self._size_cache[key] = new
        if new is None:
            return
        delta = None if old is None else new - old
        if delta == 0:
            return
        self._emit(
            "modified",
            key,
            is_dir=False,
            size_bytes=new,
            size_delta=delta,
        )

    def on_moved(self, event: FileSystemEvent) -> None:
        src = Path(event.src_path)
        dest = Path(event.dest_path)
        if self._is_self_data(src) or self._is_self_data(dest):
            return
        if should_skip_path(src, self.cfg) and should_skip_path(dest, self.cfg):
            return
        size = None if event.is_directory else _file_size(dest)
        with self._lock:
            old = self._size_cache.pop(str(src), None)
            if size is not None:
                self._size_cache[str(dest)] = size
            elif old is not None:
                self._size_cache[str(dest)] = old
                size = old
        self._emit(
            "moved",
            str(dest),
            is_dir=bool(event.is_directory),
            size_bytes=size,
            size_delta=0,
            note=f"from {src}",
        )


class WatchService:
    def __init__(self, roots: list[str] | None = None) -> None:
        init_db()
        self.cfg = load_config()
        self.roots = roots or list(self.cfg.get("roots") or ["D:\\"])
        self.observer: Observer | None = None
        self.handler = DiskEventHandler(self.cfg)
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.observer is not None:
            return
        obs = Observer()
        for root in self.roots:
            p = Path(root)
            if not p.exists():
                log.warning("skip missing root: %s", root)
                continue
            obs.schedule(self.handler, str(p), recursive=True)
            log.info("watching %s", p)
        obs.daemon = True
        obs.start()
        self.observer = obs

    def stop(self) -> None:
        if self.observer is None:
            return
        self.observer.stop()
        self.observer.join(timeout=5)
        self.observer = None

    @property
    def running(self) -> bool:
        return self.observer is not None and self.observer.is_alive()


def run_forever(roots: list[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    svc = WatchService(roots)
    svc.start()
    print("Disk watch running. Ctrl+C to stop.")
    print("Roots:", ", ".join(svc.roots))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        svc.stop()


if __name__ == "__main__":
    run_forever()
