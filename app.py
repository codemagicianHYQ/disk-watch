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
  .block-container {
    padding-top: 1.0rem !important;
    padding-bottom: 1.4rem !important;
    max-width: 1180px;
  }
  header[data-testid="stHeader"] {
    background: transparent !important;
  }
  div[data-testid="stToolbar"] { min-height: 2rem !important; }
  h1, h2, h3 { margin-top: 0 !important; }
  .dw-title {
    font-size: 1.35rem; font-weight: 750; margin: 0 0 .15rem; letter-spacing: -.02em;
  }
  .dw-sub { color: #94a3b8; font-size: .82rem; margin: 0 0 .55rem; }
  .dw-row {
    display: flex; flex-wrap: wrap; gap: .45rem; margin: 0 0 .55rem;
  }
  .dw-card {
    flex: 1 1 140px; min-width: 130px;
    border: 1px solid rgba(148,163,184,.18);
    border-radius: 10px;
    padding: .42rem .6rem;
    background: linear-gradient(180deg, rgba(255,255,255,.04), rgba(255,255,255,.015));
  }
  .dw-card .k { font-size: .72rem; color: #94a3b8; margin-bottom: .12rem; }
  .dw-card .v { font-size: .92rem; font-weight: 650; color: #e2e8f0; word-break: break-all; }
  .dw-card .v.hot { color: #fb7185; }
  .dw-card .v.ok { color: #34d399; }
  .stTabs [data-baseweb="tab-panel"] { padding-top: .55rem !important; }
  div.stButton > button { border-radius: 9px !important; padding-top: .35rem !important; padding-bottom: .35rem !important; }
</style>
""",
    unsafe_allow_html=True,
)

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

st.markdown('<p class="dw-title">▣ 磁盘监控</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="dw-sub">实时增删改 · 时段统计 · 快照对比找出空间去向</p>',
    unsafe_allow_html=True,
)

st.markdown(
    f"""
<div class="dw-row">
  <div class="dw-card"><div class="k">监控</div><div class="v">{'运行中' if daemon_on else '未启动'}</div></div>
  <div class="dw-card"><div class="k">磁盘</div><div class="v">{free_txt[0] if free_txt else '-'}</div></div>
  <div class="dw-card"><div class="k">最近事件</div><div class="v">{recent_ts}</div></div>
  <div class="dw-card"><div class="k">快照</div><div class="v">{snap_n}</div></div>
</div>
""",
    unsafe_allow_html=True,
)

b1, b2, b3, b4, b5 = st.columns([1, 1, 0.8, 1.2, 1.1])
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
    auto = st.toggle("自动刷新", value=False, help="约每 8 秒刷新一次")
with b5:
    if st.button("清理 30 天前", use_container_width=True):
        n = purge_events_older_than(30)
        st.toast(f"已清理 {n} 条")

tab_live, tab_snap, tab_drive, tab_cfg = st.tabs(
    ["实时事件", "快照对比", "空间趋势", "设置"]
)

with tab_live:
    f1, f2, f3, f4 = st.columns([1.0, 1.0, 1.5, 0.95])
    with f1:
        action_label = st.selectbox("类型", list(ACTION_FILTER.keys()))
    with f2:
        hours = st.selectbox(
            "统计时段",
            [1, 6, 24, 72, 168, 0],
            index=1,
            format_func=lambda x: "不限" if x == 0 else f"近 {x} 小时",
        )
    with f3:
        q = st.text_input("路径包含", placeholder="Games / .next / Document")
    with f4:
        min_mb = st.number_input("最小变化 MB", min_value=0.0, value=1.0, step=1.0)

    since = None if hours == 0 else time.time() - hours * 3600
    period_label = "全部时间" if hours == 0 else f"近 {hours} 小时"
    path_q = q.strip() or None
    min_delta = int(min_mb * 1024 * 1024)

    summary = summarize_events(
        since_ts=since,
        path_contains=path_q,
        min_abs_delta=min_delta,
        top_n=12,
    )
    net = int(summary["net_bytes"])
    net_cls = "hot" if net > 0 else ("ok" if net < 0 else "")
    net_sign = "+" if net > 0 else ""

    st.markdown(
        f"""
<div class="dw-row">
  <div class="dw-card"><div class="k">{period_label} · 净变化</div>
    <div class="v {net_cls}">{net_sign}{fmt_bytes(net)}</div></div>
  <div class="dw-card"><div class="k">新增占用</div>
    <div class="v hot">+{fmt_bytes(summary['grew_bytes'])}</div></div>
  <div class="dw-card"><div class="k">释放空间</div>
    <div class="v ok">-{fmt_bytes(summary['freed_bytes'])}</div></div>
  <div class="dw-card"><div class="k">事件数</div>
    <div class="v">{summary['event_count']}</div></div>
  <div class="dw-card"><div class="k">创建 / 删除 / 修改</div>
    <div class="v">{summary['counts']['created']} / {summary['counts']['deleted']} / {summary['counts']['modified']}</div></div>
</div>
""",
        unsafe_allow_html=True,
    )

    g1, g2 = st.columns(2)
    with g1:
        st.caption("时段内占用增加 Top")
        grow_rows = summary["top_grow"]
        if grow_rows:
            st.dataframe(
                pd.DataFrame(
                    [{"增加": fmt_bytes(d), "路径": p} for p, d in grow_rows]
                ),
                width="stretch",
                hide_index=True,
                height=260,
                column_config={
                    "增加": st.column_config.TextColumn(width="small"),
                    "路径": st.column_config.TextColumn(width="large"),
                },
            )
        else:
            st.info("该时段没有明显增加。")
    with g2:
        st.caption("时段内释放空间 Top")
        free_rows = summary["top_free"]
        if free_rows:
            st.dataframe(
                pd.DataFrame(
                    [{"释放": fmt_bytes(d), "路径": p} for p, d in free_rows]
                ),
                width="stretch",
                hide_index=True,
                height=260,
                column_config={
                    "释放": st.column_config.TextColumn(width="small"),
                    "路径": st.column_config.TextColumn(width="large"),
                },
            )
        else:
            st.info("该时段没有明显释放。")

    st.caption("明细事件（最多 800 条）")
    rows = list_events(
        limit=800,
        action=ACTION_FILTER[action_label],
        path_contains=path_q,
        since_ts=since,
        min_abs_delta=min_delta,
    )
    if not rows:
        st.info("暂无事件。先点「启动监控」，或把「最小变化 MB」调成 0。")
    else:
        st.dataframe(
            pd.DataFrame(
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
            ),
            width="stretch",
            hide_index=True,
            height=360,
            column_config={
                "时间": st.column_config.TextColumn(width="medium"),
                "动作": st.column_config.TextColumn(width="small"),
                "大小": st.column_config.TextColumn(width="small"),
                "变化": st.column_config.TextColumn(width="small"),
                "路径": st.column_config.TextColumn(width="large"),
                "备注": st.column_config.TextColumn(width="small"),
            },
        )

with tab_snap:
    st.caption("两次快照对比，最适合查「空间莫名少了几十 GB」。")
    roots = cfg.get("roots") or ["D:\\"]
    s1, s2, s3 = st.columns([2.2, 0.9, 1.2])
    with s1:
        snap_root = st.selectbox("快照根目录", options=roots, key="snap_root")
    with s2:
        depth = st.number_input(
            "深度",
            min_value=1,
            max_value=6,
            value=int(cfg.get("snapshot_max_depth", 3)),
        )
    with s3:
        note = st.text_input("备注", placeholder="装游戏前")
    if st.button("立即拍快照", type="primary", use_container_width=False):
        with st.spinner("扫描中，大盘可能要一两分钟…"):
            cfg2 = dict(cfg)
            cfg2["snapshot_max_depth"] = int(depth)
            save_config(cfg2)
            info = snapshot_tree(snap_root, max_depth=int(depth), note=note.strip())
        st.success(
            f"快照 #{info['snapshot_id']} · {info['root']} · "
            f"{info['total_h']} · {info['dirs']} 个目录"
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
        d1, d2, d3 = st.columns([2, 2, 1])
        with d1:
            new_id = st.selectbox(
                "较新",
                options=[s["id"] for s in snaps],
                format_func=lambda i: labels[i],
            )
        with d2:
            older_opts = [s["id"] for s in snaps if s["id"] != new_id] or [snaps[0]["id"]]
            old_id = st.selectbox(
                "较旧",
                options=older_opts,
                format_func=lambda i: labels.get(i, str(i)),
            )
        with d3:
            st.write("")
            st.write("")
            do_diff = st.button("对比", type="primary", use_container_width=True)
        if do_diff:
            diff = diff_snapshots(int(old_id), int(new_id), limit=80)
            grow = [x for x in diff if x["delta_bytes"] > 0]
            shrink = [x for x in diff if x["delta_bytes"] < 0]
            c_a, c_b = st.columns(2)
            with c_a:
                st.caption("体积增加最多")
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
                    height=360,
                )
            with c_b:
                st.caption("体积减少最多")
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
                    height=360,
                )

with tab_drive:
    st.caption("监控运行时约每分钟记一次剩余空间。")
    drive = st.selectbox("盘符", options=drives or ["D:"])
    stats = list_drive_stats(drive, limit=300)
    if not stats:
        st.info("暂无记录。启动监控后会自动写入。")
    else:
        # 时段内剩余空间变化
        if len(stats) >= 2:
            newest, oldest = stats[0], stats[-1]
            free_delta = int(newest["free_bytes"]) - int(oldest["free_bytes"])
            st.markdown(
                f"""
<div class="dw-row">
  <div class="dw-card"><div class="k">记录跨度</div>
    <div class="v">{fmt_ts(oldest['ts'])} → {fmt_ts(newest['ts'])}</div></div>
  <div class="dw-card"><div class="k">剩余变化</div>
    <div class="v {'ok' if free_delta > 0 else ('hot' if free_delta < 0 else '')}">
      {'+' if free_delta > 0 else ''}{fmt_bytes(free_delta)}
    </div></div>
  <div class="dw-card"><div class="k">当前剩余</div>
    <div class="v">{fmt_bytes(newest['free_bytes'])}</div></div>
</div>
""",
                unsafe_allow_html=True,
            )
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
        st.line_chart(df.set_index("时间")["free"], height=220)
        st.dataframe(df.drop(columns=["free"]), width="stretch", hide_index=True, height=280)

with tab_cfg:
    st.caption("整盘监控事件会很多，也可只盯大目录。")
    roots_text = st.text_area(
        "根目录（每行一个）",
        value="\n".join(cfg.get("roots") or ["D:\\"]),
        height=100,
    )
    min_event_mb = st.number_input(
        "忽略小于 N MB 的修改事件",
        min_value=0.0,
        value=float(cfg.get("min_event_bytes") or 0) / (1024 * 1024),
        step=1.0,
        help="只影响修改；创建/删除仍记录。建议 1～10。",
    )
    skip_dirs = st.text_area(
        "跳过目录名",
        value="\n".join(cfg.get("skip_dir_names") or []),
        height=120,
    )
    if st.button("保存设置", type="primary"):
        new_cfg = dict(cfg)
        new_cfg["roots"] = [x.strip() for x in roots_text.splitlines() if x.strip()]
        new_cfg["min_event_bytes"] = int(float(min_event_mb) * 1024 * 1024)
        new_cfg["skip_dir_names"] = [x.strip() for x in skip_dirs.splitlines() if x.strip()]
        save_config(new_cfg)
        st.success("已保存。监控若在跑，请停止后再启动以加载新根目录。")
        st.rerun()
    st.caption(f"数据目录：`{ROOT / 'data'}`")

# 页面渲染完后再等待，避免首屏卡住
if auto:
    time.sleep(8)
    st.rerun()
