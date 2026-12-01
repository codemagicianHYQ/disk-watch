# -*- coding: utf-8 -*-
"""磁盘监控面板：实时事件 + 快照对比。"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from config import load_config, save_config
from db import (
    diff_snapshots,
    fmt_bytes,
    fmt_ts,
    init_db,
    list_drive_stats,
    list_events,
    list_snapshots,
    purge_events_older_than,
)
from scanner import record_drive, snapshot_tree
from watch_daemon import is_daemon_running, stop_daemon

ROOT = Path(__file__).resolve().parent

ACTION_CN = {
    "created": "创建",
    "deleted": "删除",
    "modified": "修改",
    "moved": "移动",
}
ACTION_FILTER = {
    "全部": None,
    "创建": "created",
    "删除": "deleted",
    "修改": "modified",
    "移动": "moved",
}


def action_cn(code: str | None) -> str:
    if not code:
        return "-"
    return ACTION_CN.get(str(code), str(code))


st.set_page_config(page_title="磁盘监控", page_icon="▣", layout="wide")
init_db()

st.markdown(
    """
<style>
  [data-testid="stMetricValue"] {
    font-size: 1.05rem !important;
    font-weight: 650 !important;
    white-space: nowrap !important;
    overflow: visible !important;
  }
  [data-testid="stMetricLabel"] {
    font-size: 0.8rem !important;
  }
  [data-testid="stMetric"] {
    background: rgba(255,255,255,.03);
    border: 1px solid rgba(255,255,255,.08);
    border-radius: 10px;
    padding: 0.45rem 0.65rem;
  }
  div[data-testid="stMetric"] > div { overflow: visible !important; }
</style>
""",
    unsafe_allow_html=True,
)

st.markdown("## ▣ 磁盘监控")
st.caption("实时记录增删改 · 快照对比找出「空间被谁吃了」")

cfg = load_config()
daemon_on = is_daemon_running()

drives = sorted({Path(r).drive or r[:2] for r in cfg.get("roots", []) if r})
free_txt = []
for d in drives:
    try:
        info = record_drive(d + "\\")
        free_txt.append(f"{info['drive']} 剩 {info['free_h']}")
    except OSError:
        pass
ev = list_events(limit=1)
recent_ts = fmt_ts(ev[0]["ts"]) if ev else "无"
snap_n = len(list_snapshots(200))

status_html = f"""
<div style="display:flex;flex-wrap:wrap;gap:.55rem;margin:.35rem 0 .85rem;">
  <div style="flex:1 1 160px;min-width:160px;border:1px solid rgba(255,255,255,.10);border-radius:10px;padding:.55rem .7rem;background:rgba(255,255,255,.03);">
    <div style="font-size:.75rem;opacity:.7;margin-bottom:.2rem;">监控进程</div>
    <div style="font-size:.95rem;font-weight:650;">{'运行中' if daemon_on else '未启动'}</div>
  </div>
  <div style="flex:1 1 180px;min-width:180px;border:1px solid rgba(255,255,255,.10);border-radius:10px;padding:.55rem .7rem;background:rgba(255,255,255,.03);">
    <div style="font-size:.75rem;opacity:.7;margin-bottom:.2rem;">磁盘剩余</div>
    <div style="font-size:.95rem;font-weight:650;word-break:break-all;">{free_txt[0] if free_txt else '-'}</div>
  </div>
  <div style="flex:1 1 200px;min-width:200px;border:1px solid rgba(255,255,255,.10);border-radius:10px;padding:.55rem .7rem;background:rgba(255,255,255,.03);">
    <div style="font-size:.75rem;opacity:.7;margin-bottom:.2rem;">最近事件</div>
    <div style="font-size:.95rem;font-weight:650;word-break:break-all;">{recent_ts}</div>
  </div>
  <div style="flex:1 1 120px;min-width:120px;border:1px solid rgba(255,255,255,.10);border-radius:10px;padding:.55rem .7rem;background:rgba(255,255,255,.03);">
    <div style="font-size:.75rem;opacity:.7;margin-bottom:.2rem;">快照数</div>
    <div style="font-size:.95rem;font-weight:650;">{snap_n}</div>
  </div>
</div>
"""
st.markdown(status_html, unsafe_allow_html=True)

b1, b2, b3, b4 = st.columns(4)
with b1:
    if st.button("启动监控", disabled=daemon_on, use_container_width=True):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        subprocess.Popen(
            [sys.executable, str(ROOT / "watch_daemon.py")],
            cwd=str(ROOT),
            creationflags=flags,
            close_fds=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(0.8)
        st.rerun()
with b2:
    if st.button("停止监控", disabled=not daemon_on, use_container_width=True):
        stop_daemon()
        time.sleep(0.3)
        st.rerun()
with b3:
    if st.button("刷新", use_container_width=True):
        st.rerun()
with b4:
    if st.button("清理 30 天前事件", use_container_width=True):
        n = purge_events_older_than(30)
        st.success(f"已删 {n} 条")

tab_live, tab_snap, tab_drive, tab_cfg = st.tabs(
    ["实时事件", "快照对比", "空间趋势", "设置"]
)

with tab_live:
    st.markdown("监控进程运行后，这里会刷出创建 / 删除 / 修改 / 移动。")
    f1, f2, f3, f4 = st.columns([1.2, 1.2, 1.5, 1])
    with f1:
        action_label = st.selectbox("类型", list(ACTION_FILTER.keys()))
    with f2:
        hours = st.selectbox("时间", [1, 6, 24, 72, 168, 0], format_func=lambda x: "不限" if x == 0 else f"近 {x} 小时")
    with f3:
        q = st.text_input("路径包含", placeholder="例如 Games 或 .next")
    with f4:
        min_mb = st.number_input("最小变化 MB", min_value=0.0, value=1.0, step=1.0)

    since = None if hours == 0 else time.time() - hours * 3600
    rows = list_events(
        limit=800,
        action=ACTION_FILTER[action_label],
        path_contains=q.strip() or None,
        since_ts=since,
        min_abs_delta=int(min_mb * 1024 * 1024),
    )
    if not rows:
        st.info("暂无事件。先点「启动监控」，或把「最小变化 MB」调成 0。")
    else:
        df = pd.DataFrame(
            [
                {
                    "时间": fmt_ts(r["ts"]),
                    "动作": action_cn(r["action"]),
                    "大小": fmt_bytes(r["size_bytes"]),
                    "变化": fmt_bytes(r["size_delta"]),
                    "路径": r["path"],
                    "备注": r["note"] or "",
                }
                for r in rows
            ]
        )
        st.dataframe(
            df,
            width="stretch",
            hide_index=True,
            height=480,
            column_config={
                "时间": st.column_config.TextColumn(width="medium"),
                "动作": st.column_config.TextColumn(width="small"),
                "大小": st.column_config.TextColumn(width="small"),
                "变化": st.column_config.TextColumn(width="small"),
                "路径": st.column_config.TextColumn(width="large"),
                "备注": st.column_config.TextColumn(width="medium"),
            },
        )

        # 增长排行（近时段）
        growers = [
            r
            for r in rows
            if (r.get("size_delta") or 0) > 0 or (r["action"] == "created" and (r.get("size_bytes") or 0) > 0)
        ]
        growers.sort(
            key=lambda r: int(r.get("size_delta") or r.get("size_bytes") or 0),
            reverse=True,
        )
        st.markdown("#### 本页最大新增/增长")
        top = growers[:20]
        if top:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "变化": fmt_bytes(r.get("size_delta") or r.get("size_bytes")),
                            "动作": action_cn(r["action"]),
                            "路径": r["path"],
                            "时间": fmt_ts(r["ts"]),
                        }
                        for r in top
                    ]
                ),
                width="stretch",
                hide_index=True,
            )

with tab_snap:
    st.markdown(
        "对某个根目录拍体积快照，两次对比就能看到**哪个文件夹变大了**。"
        " 比实时事件更适合查「空间莫名少了」。"
    )
    roots = cfg.get("roots") or ["D:\\"]
    s1, s2 = st.columns([2, 1])
    with s1:
        snap_root = st.selectbox("快照根目录", options=roots, key="snap_root")
    with s2:
        depth = st.number_input("扫描深度", min_value=1, max_value=6, value=int(cfg.get("snapshot_max_depth", 3)))
    note = st.text_input("备注（可选）", placeholder="例如：装游戏前")
    if st.button("立即拍快照", type="primary"):
        with st.spinner("扫描中，大盘可能要一两分钟…"):
            cfg2 = dict(cfg)
            cfg2["snapshot_max_depth"] = int(depth)
            save_config(cfg2)
            info = snapshot_tree(snap_root, max_depth=int(depth), note=note.strip())
        st.success(
            f"快照 #{info['snapshot_id']} · {info['root']} · "
            f"{info['total_h']} · {info['dirs']} 个目录节点"
        )
        st.rerun()

    snaps = list_snapshots(40)
    if len(snaps) < 1:
        st.info("还没有快照。先拍一张基线。")
    else:
        labels = {
            s["id"]: f"#{s['id']} {fmt_ts(s['ts'])} · {s['root']} · {s.get('note') or ''}"
            for s in snaps
        }
        d1, d2 = st.columns(2)
        with d1:
            new_id = st.selectbox(
                "较新快照",
                options=[s["id"] for s in snaps],
                format_func=lambda i: labels[i],
            )
        with d2:
            older_opts = [s["id"] for s in snaps if s["id"] != new_id] or [snaps[0]["id"]]
            old_id = st.selectbox(
                "较旧快照",
                options=older_opts,
                format_func=lambda i: labels.get(i, str(i)),
            )
        if st.button("对比这两次"):
            diff = diff_snapshots(int(old_id), int(new_id), limit=80)
            grow = [x for x in diff if x["delta_bytes"] > 0]
            shrink = [x for x in diff if x["delta_bytes"] < 0]
            st.markdown("#### 体积增加最多")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "增加": fmt_bytes(x["delta_bytes"]),
                            "现在": fmt_bytes(x["new_bytes"]),
                            "之前": fmt_bytes(x["old_bytes"]),
                            "路径": x["path"],
                        }
                        for x in grow[:40]
                    ]
                )
                if grow
                else pd.DataFrame(),
                width="stretch",
                hide_index=True,
            )
            st.markdown("#### 体积减少最多")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "减少": fmt_bytes(x["delta_bytes"]),
                            "现在": fmt_bytes(x["new_bytes"]),
                            "之前": fmt_bytes(x["old_bytes"]),
                            "路径": x["path"],
                        }
                        for x in shrink[:20]
                    ]
                )
                if shrink
                else pd.DataFrame(),
                width="stretch",
                hide_index=True,
            )

with tab_drive:
    st.markdown("监控运行时约每分钟记一次剩余空间；也可手动刷新上方指标。")
    drive = st.selectbox("盘符", options=drives or ["D:"])
    stats = list_drive_stats(drive, limit=300)
    if not stats:
        st.info("暂无记录。启动监控或点页面顶部会触发一次记录。")
    else:
        df = pd.DataFrame(
            [
                {
                    "时间": fmt_ts(r["ts"]),
                    "剩余": fmt_bytes(r["free_bytes"]),
                    "已用": fmt_bytes(r["used_bytes"]),
                    "总量": fmt_bytes(r["total_bytes"]),
                    "free": r["free_bytes"],
                }
                for r in reversed(stats)
            ]
        )
        st.line_chart(df.set_index("时间")["free"])
        st.dataframe(df.drop(columns=["free"]), width="stretch", hide_index=True, height=320)

with tab_cfg:
    st.markdown("监控根目录（每行一个）。整盘监控事件会很多，建议先盯 `D:\\` 或具体大目录。")
    roots_text = st.text_area(
        "根目录",
        value="\n".join(cfg.get("roots") or ["D:\\"]),
        height=120,
    )
    min_event_mb = st.number_input(
        "忽略小于 N MB 的修改事件",
        min_value=0.0,
        value=float(cfg.get("min_event_bytes") or 0) / (1024 * 1024),
        step=1.0,
        help="只影响 modified；创建/删除仍会记录。建议 1～10。",
    )
    skip_dirs = st.text_area(
        "跳过目录名",
        value="\n".join(cfg.get("skip_dir_names") or []),
        height=140,
    )
    if st.button("保存设置", type="primary"):
        new_cfg = dict(cfg)
        new_cfg["roots"] = [x.strip() for x in roots_text.splitlines() if x.strip()]
        new_cfg["min_event_bytes"] = int(float(min_event_mb) * 1024 * 1024)
        new_cfg["skip_dir_names"] = [x.strip() for x in skip_dirs.splitlines() if x.strip()]
        save_config(new_cfg)
        st.success("已保存。若监控已在跑，请停止后再启动以加载新根目录。")
        st.rerun()

    st.caption(f"数据目录：`{ROOT / 'data'}`")
