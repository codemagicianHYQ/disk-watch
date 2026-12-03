# -*- coding: utf-8 -*-
"""桌面窗口版磁盘监控：内嵌界面，不依赖浏览器标签。"""
from __future__ import annotations

import sys
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    from service import URL, ensure_backend, log_err, stop_streamlit

    if not ensure_backend():
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                0,
                "启动失败，请查看 data\\launch_error.txt 与 data\\streamlit.log",
                "磁盘监控",
                0x10,
            )
        except Exception:
            pass
        return 1

    try:
        import webview
    except ImportError:
        log_err("pywebview not installed. pip install pywebview")
        # 回退：用浏览器
        import webbrowser

        webbrowser.open(URL)
        return 0

    window = webview.create_window(
        title="磁盘监控",
        url=URL,
        width=1280,
        height=860,
        min_size=(960, 640),
        text_select=True,
    )

    def _on_closed() -> None:
        # 关闭窗口只关界面进程；文件监控守护进程继续跑
        # 下次双击会重新打开窗口。完整退出请在托盘/任务管理器结束 watch_daemon。
        try:
            stop_streamlit()
        except Exception:
            pass

    try:
        window.events.closed += _on_closed
    except Exception:
        # 旧版 pywebview 可能没有 events.closed
        pass

    webview.start(debug=False)
    _on_closed()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        from service import log_err

        log_err(f"desktop fatal: {e}\n{traceback.format_exc()}")
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, str(e), "磁盘监控", 0x10)
        except Exception:
            pass
        raise
