# -*- coding: utf-8 -*-
"""磁盘监控 · 原生桌面版（不依赖浏览器/端口）。"""
from __future__ import annotations

import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import customtkinter as ctk

from config import load_config, save_config
from disk_db import (
    diff_snapshots,
    fmt_bytes,
    fmt_ts,
    init_db,
    list_drive_stats,
    list_events,
    list_snapshots,
    purge_events_older_than,
    summarize_events,
)
from scanner import record_drive, snapshot_tree
from watcher import WatchService

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
ACTION_CN = {
    "created": "创建",
    "deleted": "删除",
    "modified": "修改",
    "moved": "移动",
    "全部": None,
}


class DiskWatchApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        init_db()
        self.cfg = load_config()
        self.watcher: WatchService | None = None
        self._watch_lock = threading.Lock()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title("磁盘监控")
        self.geometry("1180x780")
        self.minsize(960, 640)
        icon = ROOT / "assets" / "diskwatch.ico"
        if not icon.is_file():
            # PyInstaller 解压资源目录
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                icon = Path(meipass) / "assets" / "diskwatch.ico"
        if icon.is_file():
            try:
                self.iconbitmap(str(icon))
            except Exception:
                pass

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        title = ctk.CTkFrame(self, fg_color="transparent")
        title.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 0))
        ctk.CTkLabel(title, text="▣ 磁盘监控", font=ctk.CTkFont(size=20, weight="bold")).pack(
            anchor="w"
        )
        ctk.CTkLabel(
            title,
            text="原生桌面版 · 不依赖浏览器端口 · 实时文件变更 + 快照对比",
            text_color="#94a3b8",
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w")

        self._build_header()
        self._build_toolbar()
        self._build_tabs()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self.refresh_all)
        self.after(5000, self._auto_tick)

    # ---------- UI ----------
    def _build_header(self) -> None:
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=1, column=0, sticky="ew", padx=14, pady=(8, 4))
        head.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.lbl_watch = self._card(head, 0, "监控", "未启动")
        self.lbl_disk = self._card(head, 1, "磁盘", "-")
        self.lbl_recent = self._card(head, 2, "最近事件", "-")
        self.lbl_snap = self._card(head, 3, "快照", "0")

    def _card(self, parent, col: int, title: str, value: str) -> ctk.CTkLabel:
        box = ctk.CTkFrame(parent, corner_radius=10)
        box.grid(row=0, column=col, sticky="ew", padx=4)
        ctk.CTkLabel(box, text=title, text_color="#94a3b8", font=ctk.CTkFont(size=12)).pack(
            anchor="w", padx=10, pady=(8, 0)
        )
        val = ctk.CTkLabel(box, text=value, font=ctk.CTkFont(size=15, weight="bold"))
        val.pack(anchor="w", padx=10, pady=(2, 10))
        return val

    def _build_toolbar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", padx=14, pady=8)
        ctk.CTkButton(bar, text="启动监控", width=110, command=self.start_watch).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(bar, text="停止监控", width=110, fg_color="#334155", command=self.stop_watch).pack(
            side="left", padx=6
        )
        ctk.CTkButton(bar, text="刷新", width=90, fg_color="#334155", command=self.refresh_all).pack(
            side="left", padx=6
        )
        ctk.CTkButton(
            bar, text="清理 30 天前事件", width=140, fg_color="#7f1d1d", hover_color="#991b1b", command=self.purge_old
        ).pack(side="left", padx=6)

    def _build_tabs(self) -> None:
        self.tabs = ctk.CTkTabview(self)
        self.tabs.grid(row=3, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.tab_live = self.tabs.add("实时事件")
        self.tab_snap = self.tabs.add("快照对比")
        self.tab_drive = self.tabs.add("空间趋势")
        self.tab_cfg = self.tabs.add("设置")
        self._build_live_tab()
        self._build_snap_tab()
        self._build_drive_tab()
        self._build_cfg_tab()

    def _build_live_tab(self) -> None:
        top = ctk.CTkFrame(self.tab_live, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))

        self.cmb_action = ctk.CTkComboBox(
            top, values=["全部", "创建", "删除", "修改", "移动"], width=110
        )
        self.cmb_action.set("全部")
        self.cmb_action.pack(side="left", padx=(0, 8))

        self.cmb_hours = ctk.CTkComboBox(
            top, values=["近 1 小时", "近 6 小时", "近 24 小时", "近 72 小时", "不限"], width=130
        )
        self.cmb_hours.set("近 6 小时")
        self.cmb_hours.pack(side="left", padx=8)

        self.ent_path = ctk.CTkEntry(top, placeholder_text="路径包含，如 Games", width=220)
        self.ent_path.pack(side="left", padx=8)

        self.ent_min_mb = ctk.CTkEntry(top, width=80, placeholder_text="最小MB")
        self.ent_min_mb.insert(0, "1")
        self.ent_min_mb.pack(side="left", padx=8)
        ctk.CTkButton(top, text="查询", width=80, command=self.refresh_live).pack(side="left", padx=8)

        self.stats_frame = ctk.CTkFrame(self.tab_live)
        self.stats_frame.pack(fill="x", pady=(0, 8))
        self.stat_labels: dict[str, ctk.CTkLabel] = {}
        for i, key in enumerate(["净变化", "新增占用", "释放空间", "事件数", "创建/删除/修改"]):
            box = ctk.CTkFrame(self.stats_frame, corner_radius=8)
            box.grid(row=0, column=i, sticky="ew", padx=4, pady=6)
            self.stats_frame.grid_columnconfigure(i, weight=1)
            ctk.CTkLabel(box, text=key, text_color="#94a3b8", font=ctk.CTkFont(size=11)).pack(
                anchor="w", padx=8, pady=(6, 0)
            )
            lab = ctk.CTkLabel(box, text="-", font=ctk.CTkFont(size=14, weight="bold"))
            lab.pack(anchor="w", padx=8, pady=(0, 6))
            self.stat_labels[key] = lab

        mid = ctk.CTkFrame(self.tab_live, fg_color="transparent")
        mid.pack(fill="both", expand=True)
        mid.grid_columnconfigure((0, 1), weight=1)
        mid.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(mid, text="占用增加 Top", anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(mid, text="释放空间 Top", anchor="w").grid(row=0, column=1, sticky="w")
        self.tree_grow = self._make_tree(mid, ("增加", "路径"), (90, 420))
        self.tree_grow.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=4)
        self.tree_free = self._make_tree(mid, ("释放", "路径"), (90, 420))
        self.tree_free.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=4)

        ctk.CTkLabel(self.tab_live, text="明细事件", anchor="w").pack(fill="x", pady=(8, 2))
        self.tree_events = self._make_tree(
            self.tab_live, ("时间", "动作", "大小", "变化", "路径"), (150, 60, 80, 80, 520)
        )
        self.tree_events.pack(fill="both", expand=True, pady=(0, 4))

    def _build_snap_tab(self) -> None:
        top = ctk.CTkFrame(self.tab_snap, fg_color="transparent")
        top.pack(fill="x", pady=6)
        roots = self.cfg.get("roots") or ["D:\\"]
        self.cmb_snap_root = ctk.CTkComboBox(top, values=list(roots), width=360)
        self.cmb_snap_root.set(roots[0])
        self.cmb_snap_root.pack(side="left", padx=(0, 8))
        self.ent_depth = ctk.CTkEntry(top, width=60)
        self.ent_depth.insert(0, str(self.cfg.get("snapshot_max_depth", 3)))
        self.ent_depth.pack(side="left", padx=8)
        self.ent_note = ctk.CTkEntry(top, placeholder_text="备注", width=160)
        self.ent_note.pack(side="left", padx=8)
        ctk.CTkButton(top, text="立即拍快照", command=self.take_snapshot).pack(side="left", padx=8)

        row = ctk.CTkFrame(self.tab_snap, fg_color="transparent")
        row.pack(fill="x", pady=6)
        self.cmb_snap_new = ctk.CTkComboBox(row, values=["暂无快照"], width=420)
        self.cmb_snap_new.pack(side="left", padx=(0, 8))
        self.cmb_snap_old = ctk.CTkComboBox(row, values=["暂无快照"], width=420)
        self.cmb_snap_old.pack(side="left", padx=8)
        ctk.CTkButton(row, text="对比", width=90, command=self.compare_snapshots).pack(side="left", padx=8)

        body = ctk.CTkFrame(self.tab_snap, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure((0, 1), weight=1)
        body.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(body, text="体积增加最多").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(body, text="体积减少最多").grid(row=0, column=1, sticky="w")
        self.tree_snap_up = self._make_tree(body, ("增加", "现在", "之前", "路径"), (80, 80, 80, 300))
        self.tree_snap_up.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        self.tree_snap_down = self._make_tree(body, ("减少", "现在", "之前", "路径"), (80, 80, 80, 300))
        self.tree_snap_down.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        self._snap_map: dict[str, int] = {}

    def _build_drive_tab(self) -> None:
        top = ctk.CTkFrame(self.tab_drive, fg_color="transparent")
        top.pack(fill="x", pady=6)
        drives = sorted({Path(r).drive or r[:2] for r in (self.cfg.get("roots") or ["D:\\"]) if r}) or ["D:"]
        self.cmb_drive = ctk.CTkComboBox(top, values=drives, width=120)
        self.cmb_drive.set(drives[0])
        self.cmb_drive.pack(side="left")
        ctk.CTkButton(top, text="刷新曲线数据", width=120, command=self.refresh_drive).pack(
            side="left", padx=8
        )
        self.lbl_drive_summary = ctk.CTkLabel(self.tab_drive, text="-", anchor="w")
        self.lbl_drive_summary.pack(fill="x", pady=4)
        self.tree_drive = self._make_tree(
            self.tab_drive, ("时间", "剩余", "已用", "总量"), (160, 120, 120, 120)
        )
        self.tree_drive.pack(fill="both", expand=True)

    def _build_cfg_tab(self) -> None:
        ctk.CTkLabel(self.tab_cfg, text="监控根目录（每行一个）", anchor="w").pack(fill="x", pady=(8, 2))
        self.txt_roots = ctk.CTkTextbox(self.tab_cfg, height=100)
        self.txt_roots.pack(fill="x")
        self.txt_roots.insert("1.0", "\n".join(self.cfg.get("roots") or ["D:\\"]))

        row = ctk.CTkFrame(self.tab_cfg, fg_color="transparent")
        row.pack(fill="x", pady=10)
        ctk.CTkLabel(row, text="忽略小于 N MB 的修改").pack(side="left")
        self.ent_ignore_mb = ctk.CTkEntry(row, width=80)
        self.ent_ignore_mb.insert(0, str((self.cfg.get("min_event_bytes") or 0) / (1024 * 1024)))
        self.ent_ignore_mb.pack(side="left", padx=8)

        ctk.CTkLabel(self.tab_cfg, text="跳过目录名（每行一个）", anchor="w").pack(fill="x", pady=(8, 2))
        self.txt_skip = ctk.CTkTextbox(self.tab_cfg, height=140)
        self.txt_skip.pack(fill="x")
        self.txt_skip.insert("1.0", "\n".join(self.cfg.get("skip_dir_names") or []))

        ctk.CTkButton(self.tab_cfg, text="保存设置", command=self.save_settings).pack(anchor="w", pady=12)
        ctk.CTkLabel(
            self.tab_cfg,
            text=f"数据目录：{ROOT / 'data'}",
            text_color="#94a3b8",
            anchor="w",
        ).pack(fill="x")

    def _make_tree(self, parent, columns: tuple[str, ...], widths: tuple[int, ...]) -> ttk.Treeview:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background="#111827",
            foreground="#e5e7eb",
            fieldbackground="#111827",
            rowheight=26,
            borderwidth=0,
        )
        style.configure("Treeview.Heading", background="#1f2937", foreground="#e5e7eb")
        style.map("Treeview", background=[("selected", "#1d4ed8")])
        wrap = ctk.CTkFrame(parent, fg_color="#111827")
        tree = ttk.Treeview(wrap, columns=columns, show="headings", height=12)
        for col, w in zip(columns, widths):
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="w")
        sy = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sy.set)
        tree.pack(side="left", fill="both", expand=True)
        sy.pack(side="right", fill="y")
        # 把 wrap 交给调用方 pack/grid：返回 tree，但需把 wrap 挂到 parent
        # 简化：直接把 wrap 作为 tree 的 master 已完成；调用方对 tree.pack 无效
        # 改用：返回 wrap，并挂 tree 属性
        wrap.tree = tree  # type: ignore[attr-defined]
        return wrap  # type: ignore[return-value]

    def _tree(self, wrap) -> ttk.Treeview:
        return wrap.tree

    def _clear_tree(self, wrap) -> None:
        tree = self._tree(wrap)
        for i in tree.get_children():
            tree.delete(i)

    # ---------- logic ----------
    def _hours_value(self) -> int:
        m = {
            "近 1 小时": 1,
            "近 6 小时": 6,
            "近 24 小时": 24,
            "近 72 小时": 72,
            "不限": 0,
        }
        return m.get(self.cmb_hours.get(), 6)

    def _action_code(self) -> str | None:
        label = self.cmb_action.get()
        mapping = {"全部": None, "创建": "created", "删除": "deleted", "修改": "modified", "移动": "moved"}
        return mapping.get(label)

    def _min_delta(self) -> int:
        try:
            return int(float(self.ent_min_mb.get() or 0) * 1024 * 1024)
        except ValueError:
            return 0

    def start_watch(self) -> None:
        with self._watch_lock:
            if self.watcher and self.watcher.running:
                messagebox.showinfo("磁盘监控", "监控已在运行")
                return
            roots = list(self.cfg.get("roots") or ["D:\\"])
            self.watcher = WatchService(roots)
            self.watcher.start()
        self.refresh_header()
        messagebox.showinfo("磁盘监控", "已启动监控（本进程内，不占用浏览器端口）")

    def stop_watch(self) -> None:
        with self._watch_lock:
            if self.watcher:
                self.watcher.stop()
                self.watcher = None
        self.refresh_header()

    def purge_old(self) -> None:
        n = purge_events_older_than(30)
        messagebox.showinfo("磁盘监控", f"已清理 {n} 条")
        self.refresh_live()

    def refresh_header(self) -> None:
        running = bool(self.watcher and self.watcher.running)
        self.lbl_watch.configure(text="运行中" if running else "未启动")
        free_txt = "-"
        for d in sorted({Path(r).drive or r[:2] for r in (self.cfg.get("roots") or []) if r}):
            try:
                info = record_drive(d + "\\")
                free_txt = f"{info['drive']} 剩 {info['free_h']}"
                break
            except OSError:
                continue
        self.lbl_disk.configure(text=free_txt)
        ev = list_events(limit=1)
        self.lbl_recent.configure(text=fmt_ts(ev[0]["ts"]) if ev else "无")
        self.lbl_snap.configure(text=str(len(list_snapshots(200))))

    def refresh_live(self) -> None:
        hours = self._hours_value()
        since = None if hours == 0 else time.time() - hours * 3600
        path_q = self.ent_path.get().strip() or None
        min_delta = self._min_delta()
        summary = summarize_events(
            since_ts=since, path_contains=path_q, min_abs_delta=min_delta, top_n=12
        )
        net = int(summary["net_bytes"])
        sign = "+" if net > 0 else ""
        self.stat_labels["净变化"].configure(text=f"{sign}{fmt_bytes(net)}")
        self.stat_labels["新增占用"].configure(text=f"+{fmt_bytes(summary['grew_bytes'])}")
        self.stat_labels["释放空间"].configure(text=f"-{fmt_bytes(summary['freed_bytes'])}")
        self.stat_labels["事件数"].configure(text=str(summary["event_count"]))
        c = summary["counts"]
        self.stat_labels["创建/删除/修改"].configure(
            text=f"{c['created']} / {c['deleted']} / {c['modified']}"
        )

        self._clear_tree(self.tree_grow)
        for p, d in summary["top_grow"]:
            self._tree(self.tree_grow).insert("", "end", values=(fmt_bytes(d), p))
        self._clear_tree(self.tree_free)
        for p, d in summary["top_free"]:
            self._tree(self.tree_free).insert("", "end", values=(fmt_bytes(d), p))

        rows = list_events(
            limit=500,
            action=self._action_code(),
            path_contains=path_q,
            since_ts=since,
            min_abs_delta=min_delta,
        )
        self._clear_tree(self.tree_events)
        for r in rows:
            self._tree(self.tree_events).insert(
                "",
                "end",
                values=(
                    fmt_ts(r["ts"]),
                    ACTION_CN.get(str(r["action"]), r["action"]),
                    fmt_bytes(r["size_bytes"]),
                    fmt_bytes(r["size_delta"]),
                    r["path"],
                ),
            )

    def refresh_snapshots_combo(self) -> None:
        snaps = list_snapshots(40)
        self._snap_map.clear()
        labels = []
        for s in snaps:
            label = f"#{s['id']} {fmt_ts(s['ts'])} · {s['root']} · {s.get('note') or ''}"
            labels.append(label)
            self._snap_map[label] = int(s["id"])
        if not labels:
            labels = ["暂无快照"]
        self.cmb_snap_new.configure(values=labels)
        self.cmb_snap_old.configure(values=labels)
        self.cmb_snap_new.set(labels[0])
        self.cmb_snap_old.set(labels[1] if len(labels) > 1 else labels[0])

    def take_snapshot(self) -> None:
        root = self.cmb_snap_root.get().strip() or "D:\\"
        try:
            depth = int(self.ent_depth.get() or 3)
        except ValueError:
            depth = 3
        note = self.ent_note.get().strip()

        def job() -> None:
            try:
                cfg2 = dict(self.cfg)
                cfg2["snapshot_max_depth"] = depth
                save_config(cfg2)
                self.cfg = cfg2
                info = snapshot_tree(root, max_depth=depth, note=note)
                self.after(
                    0,
                    lambda: messagebox.showinfo(
                        "磁盘监控",
                        f"快照 #{info['snapshot_id']} 完成\n{info['root']}\n{info['total_h']}",
                    ),
                )
                self.after(0, self.refresh_snapshots_combo)
                self.after(0, self.refresh_header)
            except Exception as e:
                self.after(0, lambda: messagebox.showerror("磁盘监控", str(e)))

        threading.Thread(target=job, daemon=True).start()
        messagebox.showinfo("磁盘监控", "正在扫描，大盘可能需要一两分钟…")

    def compare_snapshots(self) -> None:
        new_l = self.cmb_snap_new.get()
        old_l = self.cmb_snap_old.get()
        if new_l not in self._snap_map or old_l not in self._snap_map:
            messagebox.showwarning("磁盘监控", "请先拍至少两张快照")
            return
        diff = diff_snapshots(self._snap_map[old_l], self._snap_map[new_l], limit=80)
        self._clear_tree(self.tree_snap_up)
        self._clear_tree(self.tree_snap_down)
        for x in diff:
            if x["delta_bytes"] > 0:
                self._tree(self.tree_snap_up).insert(
                    "",
                    "end",
                    values=(
                        fmt_bytes(x["delta_bytes"]),
                        fmt_bytes(x["new_bytes"]),
                        fmt_bytes(x["old_bytes"]),
                        x["path"],
                    ),
                )
            elif x["delta_bytes"] < 0:
                self._tree(self.tree_snap_down).insert(
                    "",
                    "end",
                    values=(
                        fmt_bytes(x["delta_bytes"]),
                        fmt_bytes(x["new_bytes"]),
                        fmt_bytes(x["old_bytes"]),
                        x["path"],
                    ),
                )

    def refresh_drive(self) -> None:
        drive = self.cmb_drive.get()
        stats = list_drive_stats(drive, limit=200)
        self._clear_tree(self.tree_drive)
        if len(stats) >= 2:
            newest, oldest = stats[0], stats[-1]
            delta = int(newest["free_bytes"]) - int(oldest["free_bytes"])
            sign = "+" if delta > 0 else ""
            self.lbl_drive_summary.configure(
                text=(
                    f"{fmt_ts(oldest['ts'])} → {fmt_ts(newest['ts'])} · "
                    f"剩余变化 {sign}{fmt_bytes(delta)} · 当前 {fmt_bytes(newest['free_bytes'])}"
                )
            )
        else:
            self.lbl_drive_summary.configure(text="暂无足够记录（启动监控后会自动写入）")
        for r in stats:
            self._tree(self.tree_drive).insert(
                "",
                "end",
                values=(
                    fmt_ts(r["ts"]),
                    fmt_bytes(r["free_bytes"]),
                    fmt_bytes(r["used_bytes"]),
                    fmt_bytes(r["total_bytes"]),
                ),
            )

    def save_settings(self) -> None:
        roots = [x.strip() for x in self.txt_roots.get("1.0", "end").splitlines() if x.strip()]
        skip = [x.strip() for x in self.txt_skip.get("1.0", "end").splitlines() if x.strip()]
        try:
            mb = float(self.ent_ignore_mb.get() or 0)
        except ValueError:
            mb = 0
        cfg = dict(self.cfg)
        cfg["roots"] = roots or ["D:\\"]
        cfg["skip_dir_names"] = skip
        cfg["min_event_bytes"] = int(mb * 1024 * 1024)
        save_config(cfg)
        self.cfg = cfg
        self.cmb_snap_root.configure(values=cfg["roots"])
        messagebox.showinfo("磁盘监控", "已保存。若监控在跑，请停止后再启动以加载新根目录。")

    def refresh_all(self) -> None:
        self.refresh_header()
        self.refresh_live()
        self.refresh_snapshots_combo()
        self.refresh_drive()

    def _auto_tick(self) -> None:
        if self.watcher and self.watcher.running:
            self.refresh_header()
        self.after(5000, self._auto_tick)

    def _on_close(self) -> None:
        if self.watcher and self.watcher.running:
            if not messagebox.askyesno("磁盘监控", "监控仍在运行，关闭窗口将停止监控。确定退出？"):
                return
            self.stop_watch()
        self.destroy()


def main() -> None:
    app = DiskWatchApp()
    app.mainloop()


if __name__ == "__main__":
    main()
