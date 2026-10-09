"""Native client/QML edge probe with fake dependencies and temporary settings."""
import ctypes
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = "windows:darkmode=0"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"

from app import win32_helper as wh
from tests.manual_object_workspace_acceptance import FormalWorkspace


def run():
    fixture = FormalWorkspace({"size": [960, 680], "theme": "dark", "sidebar": 64, "scale": 1},
                              ROOT / ".artifacts/object-workspace/visual/max-edge-probe", native=True)
    window = fixture.window
    hwnd = int(window.winId())

    def record(mode):
        rectangle, origin = wh.wintypes.RECT(), wh.wintypes.POINT()
        wh.user32.GetClientRect(ctypes.c_void_p(hwnd), ctypes.byref(rectangle))
        wh.user32.ClientToScreen(ctypes.c_void_p(hwnd), ctypes.byref(origin))
        data = {"mode": mode, "qt": [window.width(), window.height(), window.devicePixelRatio()],
                "client": [origin.x, origin.y, rectangle.right, rectangle.bottom],
                "margins": str(window.property("_q_windowsCustomMargins"))}
        print(json.dumps(data), flush=True)
        return data

    try:
        fixture.workspace(1)
        record("normal")
        window.showMaximized()
        fixture.wait(350)
        maximized = record("maximized")
        assert abs(maximized["qt"][0] * maximized["qt"][2] - maximized["client"][2]) <= 1
        assert abs(maximized["qt"][1] * maximized["qt"][2] - maximized["client"][3]) <= 1
        window.showMinimized()
        fixture.wait(150)
        window.showMaximized()
        fixture.wait(350)
        recovered = record("maximized-restored")
        assert recovered["qt"] == maximized["qt"] and recovered["client"] == maximized["client"]
        fixture.capture("maximized-restored")
        fixture.seed_monitor(True)
        task = fixture.backend.task
        items = fixture.backend.friends.build_items()
        task._task_id = "layout-only"
        task._step_presentation.reset("friend_add", "layout-only", items)
        task.stepPresentationChanged.emit()
        for step in ("window_bound", "add_friend_window_ready", "account_inserted", "account_searched"):
            task._on_notification("task.event", {
                "taskId": "layout-only", "itemId": items[0]["itemId"], "step": step,
                "outcome": "error" if step == "account_searched" else "success",
                "detail": "Synthetic lookup failure; no WeChat interaction" if step == "account_searched" else "",
                "errorCode": "TARGET_NOT_FOUND" if step == "account_searched" else "",
                "done": int(step == "account_searched"), "total": len(items), "recoverable": False,
            })
        fixture.wait(150)
        fixture.capture("friend-step-flow")
        fixture.clear_monitor()
        fixture.safety()
        window.showNormal()
        fixture.wait(350)
        restored = record("restored")
        assert restored["qt"][:2] == [960, 680]
        assert abs(restored["qt"][0] * restored["qt"][2] - restored["client"][2]) <= 1
    finally:
        fixture.close()


if __name__ == "__main__":
    run()
