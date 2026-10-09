"""Safe visual/layout acceptance for the formal C-object workspaces.

Default: offscreen, software-rendered main.qml, fictional fixtures only.
Examples (run from the repository root):
  python tests/manual_object_workspace_acceptance.py --sizes 960x680 --scales 1
  python tests/manual_object_workspace_acceptance.py --check-only
  python tests/manual_object_workspace_acceptance.py --native-desktop

The last command is an explicit desktop opt-in. It additionally attempts native
cases; oversized native windows are reported as skipped, not resized or passed.
Qt scale emulation is NOT a change to Windows DPI. No global OS settings change.
Only UI/layout interactions are exercised, never send/read/export/recovery RPCs.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
VISUAL = ROOT / ".artifacts/object-workspace/visual"
SIZES = ((960, 680), (1320, 880), (1920, 1080))
SCENES = ("message", "friend", "contact", "message-monitor", "friend-monitor", "settings")
SCALE_NOTICE = ("QtScale emulation is NOT actual changed Windows DPI. "
                "QT_SCALE_FACTOR is subprocess-local; global OS scaling is never changed. "
                "Offscreen results do not establish native desktop/DWM appearance.")
OFFSCREEN_NOTICE = ("Native capture is required for visual fidelity. The offscreen software backend "
                    "may not render MultiEffect/SVG icon effects; PNGs establish geometry/content only, "
                    "not icon visibility, Acrylic/DWM appearance, or actual Windows DPI acceptance.")
NAMES = ("\u6797\u6653", "\u5468\u5b81", "\u9648\u6708", "\u8d75\u8fb0", "\u8bb8\u5b89", "\u82cf\u79be")
CONTROLS = {
    "recipients": "messageRecipientsPanel", "preview": "messagePreviewPanel",
    "recipientsToggle": "messageRecipientsToggleButton", "previewToggle": "messagePreviewToggleButton",
    "friendContentToggle": "friendContentToggleButton", "accounts": "contactAccountPane",
    "accountsToggle": "contactAccountToggleButton", "stepsToggle": "taskStepsToggleButton",
}
PALETTES = {
    "light": {"clPrimary": "#f87c40", "clBgPrimary": "#ffffff", "clBgWindow": "#f4f6f8",
              "clTextPrimary": "#1f242b", "clBorder": "#e5e8ed"},
    "dark": {"clPrimary": "#f87c40", "clBgPrimary": "#292d32", "clBgWindow": "#23262a",
             "clTextPrimary": "#edf0f3", "clBorder": "#393f47"},
}


def safe_output(path):
    path = Path(path).resolve()
    if not path.is_relative_to(VISUAL.resolve()):
        raise ValueError(f"Output must be under {VISUAL}")
    return path


def build_cases(sizes=SIZES, themes=("light", "dark"), sidebars=(216, 64), scales=(1.0, 1.5, 2.0)):
    return [{"size": list(size), "theme": theme, "sidebar": sidebar, "scale": float(scale)}
            for size, theme, sidebar, scale in itertools.product(sizes, themes, sidebars, scales)]


def case_name(case):
    width, height = case["size"]
    return f"{width}x{height}-{case['theme']}-side{case['sidebar']}-qt{case['scale']:g}"


def child_environment(scale, *, native):
    env = dict(os.environ)
    for key in ("QT_SCREEN_SCALE_FACTORS", "QT_DEVICE_PIXEL_RATIO", "QSG_RHI_BACKEND",
                "QT_QUICK_BACKEND", "QMLSCENE_DEVICE", "QT_FONT_DPI", "QT_QPA_FONTDIR", "QT_SCALE_FACTOR_ROUNDING_POLICY"):
        env.pop(key, None)
    env.update(PYTHONPATH=str(ROOT), QT_SCALE_FACTOR=f"{scale:g}", QT_AUTO_SCREEN_SCALE_FACTOR="0",
               QT_ENABLE_HIGHDPI_SCALING="1", QT_SCALE_FACTOR_ROUNDING_POLICY="PassThrough",
               QT_QUICK_CONTROLS_STYLE="Basic", WECHAT_COURIER_ACCEPTANCE="0",
               WECHAT_COURIER_DEMO="0", QT_QPA_PLATFORM="windows:darkmode=0" if native else "offscreen")
    if not native:
        env["QT_QUICK_BACKEND"] = "software"
    return env


def assert_column_edges(widths, header_edges, row_edges, tolerance=1.0):
    assert len(widths) == len(header_edges) == len(row_edges), "Missing full table column geometry"
    origin = header_edges[0]
    edge = origin
    for column, (width, header, row) in enumerate(zip(widths, header_edges, row_edges)):
        assert width > 0, f"Zero-width column {column}"
        assert abs(header - edge) <= tolerance, f"Header column {column} edge: {header} != {edge}"
        assert abs(row - header) <= tolerance, f"Row column {column} edge: {row} != {header}"
        edge += width


def capture_in_order(native, desktop, client):
    if native:
        desktop()
    client()


def wait_for_condition(condition, pump, *, timeout=3, now=time.monotonic):
    deadline = now() + timeout
    while not condition() and now() < deadline:
        pump(10)
    assert condition(), "Timed out waiting for formal QML state"


def rectangle_fits(rectangle, width, height):
    return (rectangle["width"] > 0 and rectangle["height"] > 0
            and rectangle["x"] >= -1 and rectangle["y"] >= -1
            and rectangle["x"] + rectangle["width"] <= width + 1
            and rectangle["y"] + rectangle["height"] <= height + 1)


def write_report(path, data):
    path = safe_output(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def reference_evidence():
    return [{"path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in sorted((ROOT / "prototypes/fuge-ui-redesign").glob("workflow.*")) if path.is_file()]


class FormalWorkspace:
    """The real backend/QML with inert dependencies and temporary QSettings."""

    def __init__(self, case, output, native=False, check_only=False):
        from PySide6.QtCore import QUrl, qInstallMessageHandler, qVersion
        from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QImage, QColor
        from PySide6.QtQml import QQmlApplicationEngine
        from app.window_shell import WindowShellController, configure_native_renderer
        from app.friend_import import load_friend_records
        from tests.test_v3_controllers import FakeAgentClient, make_backend

        self.case, self.output, self.native = case, safe_output(output), native
        self.check_only = check_only
        self.output.mkdir(parents=True, exist_ok=True)
        self.messages, self.violations, self.reader_starts = [], [], 0
        self.layout_settles = []
        self.old_handler = qInstallMessageHandler(lambda _kind, _context, message: self.messages.append(message))
        self.app = QGuiApplication([])
        configure_native_renderer()
        self.fonts = []
        if os.name == "nt":
            for name in ("msyh.ttc", "msyhbd.ttc"):
                self.fonts.append({"file": name, "id": QFontDatabase.addApplicationFont(f"C:/Windows/Fonts/{name}")})
        self.app.setFont(QFont("Microsoft YaHei UI"))
        self.temporary = tempfile.TemporaryDirectory(prefix="courier-object-visual-")
        self.backend, self.client = make_backend(Path(self.temporary.name))
        self.backend._version = "1.0.0"
        assert isinstance(self.client, FakeAgentClient)
        assert Path(self.backend._settings.fileName()).resolve().is_relative_to(Path(self.temporary.name).resolve())

        def forbidden(name):
            def fail(*_args, **_kwargs):
                self.violations.append(name)
                raise RuntimeError(f"Business action forbidden in visual acceptance: {name}")
            return fail

        self.client.call = forbidden("Agent RPC")
        self.client.start = forbidden("Agent start")
        self.client.restart = forbidden("Agent restart")
        self.client.grant_foreground_permission = forbidden("Agent foreground permission")

        def no_reader(*_args, **_kwargs):
            self.reader_starts += 1
            return forbidden("contacts reader start")()

        self.backend.contacts._reader.start = no_reader
        # This must precede engine.load: ContactWorkspace calls refreshAccounts.
        accounts = [{"accountId": f"wxid_fiction_{i}", "displayName": f"\u865a\u6784\u8d26\u53f7 {NAMES[i]}",
                     "directory": str(Path(self.temporary.name) / f"fictional-account-{i}"),
                     "databasePath": str(Path(self.temporary.name) / f"fictional-account-{i}/contact.db")}
                    for i in range(2)]
        self.backend.contacts._discover = lambda *_: [dict(account) for account in accounts]
        self.backend.contacts.refreshAccounts()
        self.backend.contacts.model.replace_records([
            {"nick_name": NAMES[i % 6], "remark": f"\u865a\u6784\u8054\u7cfb\u4eba {i + 1:03d}",
             "phone": f"FICTION-{i + 1:03d}", "username": f"wxid_fiction_contact_{i + 1:03d}",
             "alias": f"fictional_{i + 1:03d}", "description": "\u4ec5\u5e03\u5c40\u9a8c\u6536\uff0c\u4e0d\u4f1a\u8bfb\u53d6\u6216\u53d1\u9001", "category": "friend"}
            for i in range(72)])
        self.backend.message.recipientsText = "\n".join(NAMES)
        self.backend.message.templateText = "\u4f60\u597d {name}\uff0c\n\u8fd9\u662f\u865a\u6784\u5e03\u5c40\u9a8c\u6536\u6d88\u606f\u3002\n\u9644\u4ef6\u4ec5\u4e3a\u5408\u6210\u6837\u4f8b\uff0c\u4e0d\u4f1a\u53d1\u9001\u3002"
        fixture = self.output / "fixtures"
        fixture.mkdir(exist_ok=True)
        image = QImage(320, 180, QImage.Format_RGB32)
        image.fill(QColor("#e8f7ef"))
        assert image.save(str(fixture / "fictional-layout.png"))
        (fixture / "fictional-notes.txt").write_text("Fictional fixture only. Never sent.\n", encoding="ascii")
        for name in ("fictional-layout.png", "fictional-notes.txt"):
            self.backend.message.addFile(QUrl.fromLocalFile(str(fixture / name)).toString())
        self.backend.friends.defaultGreeting = "\u4f60\u597d {\u79f0\u547c}\uff0c\u865a\u6784\u9a8c\u6536\u6837\u4f8b\u3002"
        self.backend.friends.model.replace_records(load_friend_records([
            ["\u59d3\u540d", "\u8d26\u53f7", "\u6253\u62db\u547c\u8bed"],
            *[[NAMES[i % 6], f"wxid_mock_{i + 1:03d}", "\u865a\u6784\u9a8c\u6536 {\u79f0\u547c}"] for i in range(200)]]))
        for index in range(6):
            self.backend.friends.model.setSelected(index, True)
        assert self.backend.friends.model.validCount == 200 and self.backend.friends.model.selectedCount == 6
        self.backend.settings.sidebarCollapsed = case["sidebar"] == 64
        self.backend.settings.isDark = case["theme"] == "dark"
        self.backend.agent.applyInspection({"connected": True, "version": "4.1.13.65", "supported": True,
                                           "uiaReady": True, "processDetected": True, "sessionReady": True,
                                           "windowResponsive": True, "windowEnabled": True,
                                           "detail": "Fictional visual fixture; no WeChat connection"})
        self.client.helloReceived.emit({"capabilities": {"friendSubmitEnabled": True}})
        self.shell = WindowShellController()
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("backend", self.backend)
        self.engine.rootContext().setContextProperty("windowShell", self.shell)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "qml/main.qml")))
        assert self.engine.rootObjects(), "Formal qml/main.qml failed to load: " + "\n".join(self.messages)
        self.window = self.engine.rootObjects()[0]
        if self.native:
            self.shell.attach(self.window)
        self.wait_until(lambda: not self.find("startupLoader").isVisible(), timeout=4)
        self.window.resize(*case["size"])
        self.wait()
        self.app_root = self.find("appRoot")
        self.info = {"productVersion": "1.0.0", "qtVersion": qVersion(), "platform": self.app.platformName(),
                     "renderer": self.window.rendererInterface().graphicsApi().name,
                     "font": self.app.font().family(), "loadedFonts": self.fonts,
                     "nativeFrameEnabled": self.shell.nativeFrameEnabled,
                     "nativeFallbackReason": self.shell.fallbackReason,
                     "shellAttached": bool(self.shell._hwnd), "entrypoint": "qml/main.qml",
                     "visualFidelity": "native-desktop" if native else "geometry-only-software",
                     "visualFidelityNotice": None if native else OFFSCREEN_NOTICE}
        if os.name == "nt":
            assert all(font["id"] >= 0 for font in self.fonts), "Microsoft YaHei UI fonts failed to load"

    def wait(self, milliseconds=None):
        from PySide6.QtTest import QTest
        QTest.qWait(milliseconds if milliseconds is not None else (20 if self.check_only else 50))

    def wait_until(self, condition, timeout=3):
        wait_for_condition(condition, self.wait, timeout=timeout)

    def settle_dock_width(self, panel, expected):
        started = time.monotonic()
        before = panel.width()
        try:
            self.wait_until(lambda: abs(panel.width() - expected) <= 1)
        finally:
            self.layout_settles.append({"control": panel.objectName(), "widthBefore": before,
                                        "widthAfter": panel.width(), "expected": expected,
                                        "elapsedMs": round((time.monotonic() - started) * 1000, 2)})
        assert abs(panel.width() - expected) <= 1, f"{panel.objectName()} width {panel.width()} != {expected}"

    def settle_monitor(self, workspace, monitor):
        queue = self.find("taskQueueSurface", monitor)
        footer = self.find("taskFooter", monitor)
        pause = self.find("taskPauseButton", monitor)
        stop = self.find("taskStopButton", monitor)
        scroll = self.find("taskStatusScroll", monitor)

        def ready():
            items = [monitor, queue, footer, pause, stop]
            if monitor.property("stepsExpanded"):
                items.append(scroll)
                if (abs(scroll.width() - monitor.width()) > 1 or scroll.height() > 200
                        or self.rectangle(scroll)["y"] < self.rectangle(queue)["y"] + queue.height() - 1):
                    return False
            return (abs(monitor.width() - workspace.width()) <= 1
                    and abs(monitor.height() - workspace.height()) <= 1
                    and abs(queue.width() - monitor.width()) <= 1
                    and all(item.isVisible() and rectangle_fits(
                        self.rectangle(item), self.window.width(), self.window.height()) for item in items))

        started = time.monotonic()
        try:
            self.wait_until(ready)
        finally:
            self.layout_settles.append({"control": "taskMonitor", "stepsExpanded": monitor.property("stepsExpanded"),
                                        "queue": self.rectangle(queue), "footer": self.rectangle(footer),
                                        "elapsedMs": round((time.monotonic() - started) * 1000, 2)})

    def visual_items(self, root=None):
        root = root or self.window.contentItem()
        pending = [root]
        while pending:
            item = pending.pop()
            yield item
            pending.extend(reversed(item.childItems()))

    def find(self, name, root=None):
        from PySide6.QtCore import QObject
        matches = (root or self.window).findChildren(QObject, name)
        if not matches:
            matches = [item for item in self.visual_items(root) if item.objectName() == name]
        visible = [item for item in matches if
                   (item.isVisible() if hasattr(item, "isVisible") else item.property("visible"))]
        found = (visible or matches or [None])[0]
        assert found is not None, f"Missing formal QML control: {name}"
        return found

    def evaluate(self, source):
        from PySide6.QtQml import QQmlExpression
        expression = QQmlExpression(self.engine.contextForObject(self.window), self.window, source)
        result = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return result[0] if isinstance(result, tuple) else result

    def rectangle(self, item):
        from PySide6.QtCore import QPointF
        origin = item.mapToScene(QPointF())
        return {"x": origin.x(), "y": origin.y(), "width": item.width(), "height": item.height()}

    def inside(self, name, root=None):
        item = self.find(name, root)
        assert item.isVisible(), f"{name} is hidden"
        rect = self.rectangle(item)
        assert rect["width"] > 0 and rect["height"] > 0, f"{name} has zero size: {rect}"
        assert rect["x"] >= -1 and rect["y"] >= -1, f"{name} starts outside window: {rect}"
        assert rect["x"] + rect["width"] <= self.window.width() + 1, f"{name} overflows width: {rect}"
        assert rect["y"] + rect["height"] <= self.window.height() + 1, f"{name} overflows height: {rect}"
        return item

    def click(self, name, root=None):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest
        allowed = {"messageWorkspaceTab", "friendWorkspaceTab", "contactWorkspaceTab", "sidebarCollapseButton",
                   "sidebarSettingsButton", "settingsCloseButton", "friendRowCheckBox", *CONTROLS.values(),
                   *(f"settingsSection{i}" for i in range(4))}
        assert name in allowed, f"Not a layout-only interaction: {name}"
        item = self.inside(name, root)
        assert item.isEnabled(), f"{name} disabled"
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        QTest.mouseClick(self.window, Qt.LeftButton, pos=point.toPoint())
        self.wait()

    def workspace(self, index):
        self.click(("messageWorkspaceTab", "friendWorkspaceTab", "contactWorkspaceTab")[index])
        assert self.app_root.property("workspaceIndex") == index

    def reset_panels(self):
        from PySide6.QtCore import QMetaObject
        for name in (CONTROLS["recipients"], CONTROLS["preview"], CONTROLS["accounts"]):
            assert QMetaObject.invokeMethod(self.find(name), "resetPreference")
        self.wait()

    def snapshot(self):
        model = self.backend.friends.model
        roles = model.roleNames()
        return {"recipients": self.backend.message.recipientsText, "template": self.backend.message.templateText,
                "attachments": [Path(path).name for path in self.backend.message.filePaths],
                "friendRows": [{bytes(name).decode(): model.data(model.index(i, 0), role)
                                for role, name in roles.items()} for i in range(model.rowCount())],
                "contactRows": self.backend.contacts.model.snapshot(),
                "selectedAccount": self.backend.contacts.selectedAccountId}

    def styles(self):
        values = {"fontSizeNormal": 14, "fontSizeTitle": 20, "controlHeight": 36, "radiusMedium": 4,
                  "fontFamily": "Microsoft YaHei UI", **PALETTES[self.case["theme"]]}
        tokens = json.loads(self.evaluate("JSON.stringify({" + ",".join(
            f"{key}: String(WxTheme.{key})" for key in values) + "})"))
        for key, expected in values.items():
            assert tokens[key].lower() == str(expected).lower(), f"Style token {key}: {tokens[key]} != {expected}"
        return tokens

    def button(self, name, root=None):
        item = self.inside(name, root)
        assert abs(item.height() - 36) <= 1, f"{name} must be 36px high"
        assert item.property("font").pixelSize() == 14, f"{name} must retain 14px font"
        return self.rectangle(item)

    def check_message(self):
        self.workspace(0)
        workspace = self.inside("messageWorkspace")
        panel = self.find(CONTROLS["recipients"])
        wide = workspace.width() >= 1000
        assert panel.property("expanded") == wide, "Recipient responsive default changed"
        self.settle_dock_width(panel, 228 if wide else 0)
        preview = self.find(CONTROLS["preview"])
        assert not preview.property("expanded") and preview.width() == 0, "Preview must default closed"
        editor = self.inside("messageContentEditor")
        assert editor.width() <= 760
        assert self.find("messagePageTitle").property("font").pixelSize() == 20
        assert self.find("messageTemplateInput").property("font").pixelSize() == 14
        return {"workspace": self.rectangle(workspace), "recipients": self.rectangle(panel),
                "preview": self.rectangle(preview), "editor": self.rectangle(editor),
                "start": self.button("startMessageButton"), "recipientCount": self.backend.message.recipientCount,
                "attachmentCount": len(self.backend.message.filePaths)}

    def check_friend(self):
        self.workspace(1)
        workspace = self.inside("friendWorkspace")
        assert workspace.property("contentExpanded") is False, "Friend content must default collapsed"
        table = self.inside("friendImportTable")
        widths = workspace.property("columnWidths")
        widths = widths.toVariant() if hasattr(widths, "toVariant") else list(widths)
        assert len(widths) == 8 and sum(widths) >= 1158
        assert abs(table.property("contentWidth") - sum(widths)) <= 1
        header = self.find("friendTableHeaderContent")
        headers = [item for item in header.childItems() if item.property("text") is not None and item.width() > 0]
        assert len(headers) == 8, "All eight friend header columns must exist"
        rows = [item for item in self.visual_items(table) if item.property("itemId")
                and item.property("row") is not None and item.property("implicitHeight") == 40]
        row = next((item for item in rows if item.property("row") == 0), None)
        assert row is not None, "No rendered friend row 0"
        columns = next((item.childItems() for item in row.childItems()
                        if len(item.childItems()) == 8 and abs(item.width() - row.width()) < 1), None)
        assert columns is not None, "Eight friend row columns missing"
        edges = []
        for content_x in (0, max(0, table.property("contentWidth") - table.width())):
            table.setProperty("contentX", content_x)
            self.wait()
            header_edges = [self.rectangle(item)["x"] for item in headers]
            row_edges = [self.rectangle(item)["x"] for item in columns]
            assert_column_edges(widths, header_edges, row_edges)
            assert all(abs(item.width() - width) <= 1 for item, width in zip(columns, widths))
            edges.append({"contentX": table.property("contentX"), "header": header_edges, "row": row_edges})
        table.setProperty("contentX", 0)
        self.wait()
        bounds = self.rectangle(table)
        full_rows = [int(item.property("row")) for item in rows if item.isVisible()
                     and self.rectangle(item)["y"] >= bounds["y"] - 1
                     and self.rectangle(item)["y"] + item.height() <= bounds["y"] + bounds["height"] + 1]
        assert len(full_rows) >= 6, f"Need >=6 fully visible 40px rows, got {full_rows}"
        assert all(abs(item.height() - 40) <= 1 for item in rows)
        assert self.find("friendPageTitle").property("font").pixelSize() == 20
        return {"table": bounds, "columnWidths": widths, "edgesAtScrollExtremes": edges,
                "fullyVisibleRows": sorted(full_rows), "rowCount": self.backend.friends.model.count,
                "selectedCount": self.backend.friends.model.selectedCount, "start": self.button("startFriendsButton")}

    def check_contact(self):
        self.workspace(2)
        workspace = self.inside("contactWorkspace")
        panel = self.find(CONTROLS["accounts"])
        wide = workspace.width() >= 1000
        assert panel.property("expanded") == wide, "Account responsive default changed"
        self.settle_dock_width(panel, 228 if wide else 0)
        table = self.inside("contactTable")
        assert self.backend.contacts.model.columnCount() == 6
        widths = workspace.property("columnWidths")
        widths = widths.toVariant() if hasattr(widths, "toVariant") else list(widths)
        assert len(widths) == 6 and sum(widths) >= 1048
        seen = {}
        for offset in (0, max(0, sum(widths) - table.width())):
            table.setProperty("contentX", offset)
            self.wait()
            actual_offset = table.property("contentX")
            visible_items = {item.objectName(): item for item in self.visual_items() if item.isVisible()}
            visible_cells = {item.objectName(): item for item in self.visual_items(table) if item.isVisible()}
            for column, width in enumerate(widths):
                header = visible_items.get(f"contactHeader-{column}")
                cell = visible_cells.get(f"contactCell-0-{column}")
                if header is None or cell is None:
                    continue
                assert abs(header.width() - width) <= 1 and abs(cell.width() - width) <= 1
                assert cell.height() == 40 and header.height() == 40
                seen[column] = {"header": self.rectangle(header)["x"] + actual_offset,
                                "row": self.rectangle(cell)["x"] + actual_offset}
        assert set(seen) == set(range(6)), f"Not all six contact columns rendered: {sorted(seen)}"
        assert_column_edges(widths, [seen[i]["header"] for i in range(6)], [seen[i]["row"] for i in range(6)])
        table.setProperty("contentX", 0)
        self.wait()
        assert self.find("contactPageTitle").property("font").pixelSize() == 20
        return {"table": self.rectangle(table), "accountPanel": self.rectangle(panel),
                "columnWidths": widths, "columnEdges": seen, "rowCount": self.backend.contacts.visibleCount,
                "read": self.button("contactReadButton")}

    def seed_monitor(self, friend):
        from app.task_models import TaskDisplayItem
        task = self.backend.task
        task._set_active(False)
        task._set_kind("friend_add" if friend else "message_send")
        payload = self.backend.friends.build_items() if friend else self.backend.message.build_items()
        task.items.replace(TaskDisplayItem(target=row.get("target") or row.get("account", ""),
                                          item_id=row["itemId"], source_row=index + 1,
                                          detail="\u865a\u6784\u961f\u5217\uff0c\u4e0d\u4f1a\u6267\u884c", result="pending")
                           for index, row in enumerate(payload))
        # Only display state is seeded. Never call task.start/pause/stop or RPC.
        task._total, task._done = len(payload), 0
        task._set_phase("running")
        task._set_active(True)
        task.progressChanged.emit()
        self.wait()

    def clear_monitor(self):
        self.backend.task._set_active(False)
        self.backend.task._set_phase("idle")
        self.backend.task._set_kind("")
        self.wait()

    def check_monitor(self, friend):
        self.workspace(1 if friend else 0)
        self.seed_monitor(friend)
        workspace = self.find("friendWorkspace" if friend else "messageWorkspace")
        self.settle_monitor(workspace, self.find("taskMonitor", workspace))
        monitor = self.inside("taskMonitor", workspace)
        queue = self.inside("taskQueueSurface", monitor)
        assert abs(queue.width() - monitor.width()) <= 1
        assert abs(self.rectangle(queue)["x"] - self.rectangle(monitor)["x"]) <= 1
        assert monitor.property("stepsExpanded") is False
        assert monitor.property("logsExpanded") is False
        assert not self.find("taskStatusScroll", monitor).isVisible()
        assert self.find("taskQueueHeader", monitor).height() == 40
        assert self.find("taskQueueRow-0", monitor).height() == 40
        result = {"queue": self.rectangle(queue), "count": self.backend.task.items.rowCount(),
                  "pause": self.button("taskPauseButton", monitor), "stop": self.button("taskStopButton", monitor)}
        before = self.backend.task.items.rowCount()
        original_size = tuple(self.case["size"])
        other_size = SIZES[1] if original_size == SIZES[0] else SIZES[0]
        self.window.resize(*other_size)
        self.settle_monitor(workspace, monitor)
        assert self.backend.task.items.rowCount() == before, "Monitor resize changed queue count"
        assert abs(queue.width() - monitor.width()) <= 1
        self.inside("taskPauseButton", monitor)
        self.inside("taskStopButton", monitor)
        self.window.resize(*original_size)
        self.settle_monitor(workspace, monitor)
        result["resizePreservedQueueCount"] = True
        self.click(CONTROLS["stepsToggle"], monitor)
        assert monitor.property("stepsExpanded") is True
        self.settle_monitor(workspace, monitor)
        scroll = self.inside("taskStatusScroll", monitor)
        assert scroll.height() <= 200
        assert abs(queue.width() - monitor.width()) <= 1
        assert self.rectangle(scroll)["y"] >= self.rectangle(queue)["y"] + queue.height() - 1
        self.inside("taskPauseButton", monitor)
        self.inside("taskStopButton", monitor)
        self.click(CONTROLS["stepsToggle"], monitor)
        assert monitor.property("stepsExpanded") is False
        self.settle_monitor(workspace, monitor)
        assert self.backend.task.items.rowCount() == before
        return result

    def check_settings(self):
        self.workspace(0)
        self.click("sidebarSettingsButton")
        dialog = self.find("settingsDialog")
        assert dialog.property("opened") is True
        width, height = dialog.property("width"), dialog.property("height")
        x, y = dialog.property("x"), dialog.property("y")
        assert width == 860 and height == 620, f"Existing 860x620 settings changed: {width}x{height}"
        assert x >= 0 and y >= 0 and x + width <= self.window.width() + 1 and y + height <= self.window.height() + 1
        for section in range(4):
            self.click(f"settingsSection{section}")
            assert dialog.property("sectionIndex") == section
            self.inside("settingsCloseButton")
            self.inside("settingsDoneButton")
        self.click("settingsSection0")
        return {"x": x, "y": y, "width": width, "height": height, "sectionsChecked": 4}

    def interactions(self):
        from PySide6.QtCore import QMetaObject, Qt
        from PySide6.QtTest import QTest
        before = self.snapshot()
        assert len(before["friendRows"]) == 200 and len(before["contactRows"]) == 72
        assert self.backend.message.recipientCount == 6 and len(before["attachments"]) == 2
        self.workspace(0)
        for key, toggle in (("recipients", "recipientsToggle"), ("preview", "previewToggle")):
            panel = self.find(CONTROLS[key])
            if panel.property("expanded"):
                self.click(CONTROLS[toggle])
            self.click(CONTROLS[toggle])
            assert panel.property("expanded") is True
            if panel.property("floating"):
                assert panel.property("popupVisible") is True
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.wait()
            else:
                self.click(CONTROLS[toggle])
            assert panel.property("expanded") is False
        self.workspace(1)
        self.click(CONTROLS["friendContentToggle"])
        friend = self.find("friendWorkspace")
        assert friend.property("contentExpanded") is True
        self.workspace(2)
        self.workspace(1)
        assert friend.property("contentExpanded") is True
        self.click(CONTROLS["friendContentToggle"])
        self.click("friendRowCheckBox", self.find("friendImportTable"))
        assert self.backend.friends.model.selectedCount == 5
        self.click("friendRowCheckBox", self.find("friendImportTable"))
        assert self.backend.friends.model.selectedCount == 6
        self.workspace(2)
        panel = self.find(CONTROLS["accounts"])
        if panel.property("expanded"):
            self.click(CONTROLS["accountsToggle"])
        self.click(CONTROLS["accountsToggle"])
        assert panel.property("expanded") is True
        if panel.property("floating"):
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait()
        else:
            self.click(CONTROLS["accountsToggle"])
        assert panel.property("expanded") is False
        # A user-closed panel stays closed when resizing and switching workspaces.
        original_size = tuple(self.case["size"])
        # Cross the floating/docked threshold, then restore the requested case.
        other_size = SIZES[1] if original_size == SIZES[0] else SIZES[0]
        for size in (other_size, original_size):
            self.window.resize(*size)
            self.wait()
            for index in (0, 1, 2):
                self.workspace(index)
            assert self.find(CONTROLS["recipients"]).property("expanded") is False
            assert self.find(CONTROLS["preview"]).property("expanded") is False
            assert panel.property("expanded") is False
            assert self.snapshot() == before, "Workspace switch/resize changed records, selection or editor state"
        self.click("sidebarCollapseButton")
        expected = 216 if self.case["sidebar"] == 64 else 64
        self.settle_dock_width(self.find("workspaceSidebar"), expected)
        assert abs(self.find("workspaceSidebar").width() - expected) <= 1
        self.click("sidebarCollapseButton")
        self.settle_dock_width(self.find("workspaceSidebar"), self.case["sidebar"])
        assert abs(self.find("workspaceSidebar").width() - self.case["sidebar"]) <= 1
        self.reset_panels()
        assert self.snapshot() == before
        return {"workspaceSwitch": True, "resize": True, "manualClosedPanelPreference": True,
                "friendContentPreference": True, "selectionToggle": True, "sidebarToggle": True}

    def dpi(self):
        dpi = None
        if os.name == "nt" and self.native:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            get_dpi = user32.GetDpiForWindow
            get_dpi.argtypes, get_dpi.restype = [ctypes.c_void_p], ctypes.c_uint
            dpi = int(get_dpi(ctypes.c_void_p(int(self.window.winId()))))
        screen = self.window.screen()
        return {"GetDpiForWindow": dpi, "GetDpiForWindowUnavailableReason": None if dpi else "Offscreen has no Windows HWND",
                "devicePixelRatio": self.window.devicePixelRatio(), "screenDevicePixelRatio": screen.devicePixelRatio(),
                "logicalDotsPerInch": screen.logicalDotsPerInch(), "physicalDotsPerInch": screen.physicalDotsPerInch(),
                "QtScaleFactor": self.case["scale"], "notice": SCALE_NOTICE}

    def native_fit(self):
        geometry = self.window.screen().availableGeometry()
        width, height = self.case["size"]
        if width + 8 > geometry.width() or height + 8 > geometry.height():
            return {"reason": "Requested logical window does not fit current native desktop at this Qt scale",
                    "available": [geometry.width(), geometry.height()], "requested": [width, height]}
        self.window.setPosition(geometry.x() + (geometry.width() - width) // 2,
                                geometry.y() + (geometry.height() - height) // 2)
        self.window.raise_()
        self.window.requestActivate()
        self.wait(350)
        return None

    def capture(self, name):
        files, order = [], []

        def desktop():
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            hwnd = int(self.window.winId())
            self.window.raise_()
            self.window.requestActivate()
            from app import win32_helper as wh
            current_thread = ctypes.windll.kernel32.GetCurrentThreadId()
            foreground_thread = wh.user32.GetWindowThreadProcessId(wh.user32.GetForegroundWindow(), None)
            linked = foreground_thread != current_thread and wh.user32.AttachThreadInput(
                current_thread, foreground_thread, True)
            try:
                wh.user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
                wh.user32.SetActiveWindow(ctypes.c_void_p(hwnd))
            finally:
                if linked:
                    wh.user32.AttachThreadInput(current_thread, foreground_thread, False)
            self.wait(250)
            assert self.window.isActive() and user32.GetForegroundWindow() == hwnd, "Native window not foreground; no desktop evidence saved"
            bounds = wintypes.RECT()
            dwm = ctypes.WinDLL("dwmapi")
            assert dwm.DwmGetWindowAttribute(ctypes.c_void_p(hwnd), 9, ctypes.byref(bounds), ctypes.sizeof(bounds)) == 0
            screen = self.window.screen()
            image = screen.grabWindow(0).toImage()
            origin = screen.geometry().topLeft()
            dpr = screen.devicePixelRatio()
            x, y = bounds.left - round(origin.x() * dpr), bounds.top - round(origin.y() * dpr)
            width, height = bounds.right - bounds.left, bounds.bottom - bounds.top
            assert x >= 0 and y >= 0 and x + width <= image.width() and y + height <= image.height(), "Native desktop ROI does not fit; no client grab permitted"
            cropped = image.copy(x, y, width, height)
            path = self.output / f"{name}-desktop.png"
            assert not cropped.isNull() and cropped.save(str(path))
            files.append({"kind": "native-desktop-window-roi", "path": str(path), "pixels": [width, height]})
            order.append("desktop")

        def client():
            image = self.window.grabWindow()
            assert not image.isNull(), "Client grab is blank/null"
            dpr = self.window.devicePixelRatio()
            assert abs(image.width() - self.window.width() * dpr) <= 2
            assert abs(image.height() - self.window.height() * dpr) <= 2
            colors = {image.pixelColor(x, y).rgba() for x in range(0, image.width(), max(1, image.width() // 16))
                      for y in range(0, image.height(), max(1, image.height() // 16))}
            assert len(colors) >= 4, "Client image is uniform/blank"
            path = self.output / f"{name}-client.png"
            assert image.save(str(path))
            files.append({"kind": "native-client-after-desktop" if self.native else "offscreen-client",
                          "path": str(path), "pixels": [image.width(), image.height()], "sampleColors": len(colors)})
            order.append("client")

        capture_in_order(self.native, desktop, client)
        return {"files": files, "captureOrder": order}

    def safety(self):
        assert not self.violations, f"Forbidden actions attempted: {self.violations}"
        assert not self.client.started and not self.client.calls and self.client.restart_count == 0
        assert self.reader_starts == 0 and not self.backend.contacts._reader.processRunning
        return {"agentClass": type(self.client).__name__, "agentStarted": self.client.started,
                "agentCalls": self.client.calls, "agentRestarts": self.client.restart_count,
                "contactsReaderStarts": self.reader_starts, "discovery": "synthetic lambda installed before QML load",
                "settings": "temporary QSettings INI", "forbiddenActions": list(self.violations)}

    def close(self):
        from PySide6.QtCore import qInstallMessageHandler
        self.clear_monitor()
        self.shell.detach()
        self.backend.shutdown()
        self.window.hide()
        self.engine.deleteLater()
        self.app.processEvents()
        qInstallMessageHandler(self.old_handler)
        self.temporary.cleanup()


def exercise_case(case, output, *, native=False, check_only=False):
    report = {**case, "name": case_name(case), "mode": "native" if native else "offscreen",
              "status": "failed", "scaleNotice": SCALE_NOTICE, "scenes": [], "errors": []}
    fixture = None
    try:
        fixture = FormalWorkspace(case, output, native, check_only)
        report.update(runtime=fixture.info, dpi=fixture.dpi())
        if native:
            unfit = fixture.native_fit()
            if unfit:
                report.update(status="skipped", nativeSkip=unfit, safety=fixture.safety())
                return report
        assert fixture.window.width() == case["size"][0] and fixture.window.height() == case["size"][1], "Requested size was clamped"
        fixture.settle_dock_width(fixture.find("workspaceSidebar"), case["sidebar"])
        assert fixture.find("workspaceSidebar").width() == case["sidebar"]
        report["styles"] = fixture.styles()
        initial = fixture.snapshot()
        checks = {"message": fixture.check_message, "friend": fixture.check_friend,
                  "contact": fixture.check_contact, "message-monitor": lambda: fixture.check_monitor(False),
                  "friend-monitor": lambda: fixture.check_monitor(True), "settings": fixture.check_settings}
        for name in SCENES:
            scene = {"name": name, "status": "failed"}
            try:
                scene["geometry"] = checks[name]()
                if not check_only:
                    scene.update(fixture.capture(name))
                scene["status"] = "passed"
            except Exception:
                scene["error"] = traceback.format_exc()
                report["errors"].append({"scene": name, "error": scene["error"]})
            finally:
                if name.endswith("monitor"):
                    fixture.clear_monitor()
                if name == "settings":
                    from PySide6.QtCore import QMetaObject
                    QMetaObject.invokeMethod(fixture.find("settingsDialog"), "close")
                    fixture.wait()
            report["scenes"].append(scene)
        report["interactions"] = fixture.interactions()
        assert fixture.snapshot() == initial, "Fixture data changed after layout-only interactions"
        report["statePreserved"] = True
        report["safety"] = fixture.safety()
        report["qmlMessages"] = list(fixture.messages)
        report["knownDeprecations"] = [message for message in fixture.messages
                                       if "Injection of parameters into signal handlers is deprecated" in message]
        report["fontDatabaseAdvisories"] = [message for message in fixture.messages if
                                           not native and os.name == "nt" and
                                           message.startswith("QFontDatabase: Cannot find font directory ")]
        unexpected = [message for message in fixture.messages if message not in
                      report["knownDeprecations"] + report["fontDatabaseAdvisories"]]
        assert not unexpected, "QML/renderer diagnostics: " + "\n".join(unexpected)
        report["status"] = "failed" if report["errors"] else "passed"
    except Exception:
        report["errors"].append({"scene": "setup-or-interactions", "error": traceback.format_exc()})
    finally:
        if fixture is not None:
            report["layoutSettles"] = list(fixture.layout_settles)
            report.setdefault("qmlMessages", list(fixture.messages))
            try:
                report["safety"] = fixture.safety()
            except Exception:
                report["errors"].append({"scene": "safety", "error": traceback.format_exc()})
                report["status"] = "failed"
            try:
                fixture.close()
            except Exception:
                report["errors"].append({"scene": "cleanup", "error": traceback.format_exc()})
                report["status"] = "failed"
        write_report(Path(output) / "case-report.json", report)
    return report


def run_matrix(args):
    output = safe_output(args.output)
    output.mkdir(parents=True, exist_ok=True)
    report = {"schemaVersion": 1, "status": "running", "startedAt": datetime.now(timezone.utc).isoformat(),
              "reference": reference_evidence(), "scaleNotice": SCALE_NOTICE, "globalOSScalingChanged": False,
              "offscreenVisualFidelityNotice": OFFSCREEN_NOTICE,
              "fixture": {"names": list(NAMES), "attachments": 2, "friendRows": 200, "friendContacts": 72},
              "controls": CONTROLS, "checkOnly": args.check_only, "nativeDesktopOptIn": args.native_desktop, "cases": []}
    cases = build_cases(args.sizes, args.themes, args.sidebars, args.scales)
    modes = (False, True) if args.native_desktop else (False,)
    write_report(output / "report.json", report)
    for native in modes:
        for case in cases:
            target = output / ("native" if native else "offscreen") / case_name(case)
            target.mkdir(parents=True, exist_ok=True)
            command = [sys.executable, str(Path(__file__).resolve()), "--child-case", json.dumps(case),
                       "--output", str(target)]
            if native:
                command.append("--native-child")
            if args.check_only:
                command.append("--check-only")
            try:
                result = subprocess.run(command, cwd=ROOT, env=child_environment(case["scale"], native=native),
                                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=args.timeout)
                path = target / "case-report.json"
                child = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
                    **case, "name": case_name(case), "mode": "native" if native else "offscreen", "status": "failed",
                    "errors": [{"scene": "subprocess", "error": "Child produced no report"}]}
                child["process"] = {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
                if result.returncode != 0:
                    child["status"] = "failed"
            except subprocess.TimeoutExpired as exc:
                child = {**case, "name": case_name(case), "mode": "native" if native else "offscreen", "status": "failed",
                         "errors": [{"scene": "subprocess", "error": f"Timed out after {args.timeout}s: {exc}"}]}
            report["cases"].append(child)
            write_report(output / "report.json", report)
            print(f"{child['mode']} {child['name']}: {child['status']}", flush=True)
    report["status"] = "failed" if any(case["status"] == "failed" for case in report["cases"]) else "passed"
    report["nativeCoverageComplete"] = bool(args.native_desktop) and not args.check_only and all(
        case["status"] == "passed" for case in report["cases"] if case["mode"] == "native")
    report["nativeSkippedCases"] = [{"name": case["name"], **case["nativeSkip"]}
                                    for case in report["cases"] if case["mode"] == "native" and case["status"] == "skipped"]
    report["finishedAt"] = datetime.now(timezone.utc).isoformat()
    write_report(output / "report.json", report)
    print(f"Report: {output / 'report.json'}\n{SCALE_NOTICE}")
    return 1 if report["status"] == "failed" else 0


def parse_size(value):
    try:
        size = tuple(int(part) for part in value.lower().split("x"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Expected WIDTHxHEIGHT") from exc
    if size not in SIZES:
        raise argparse.ArgumentTypeError("Use 960x680, 1320x880 or 1920x1080")
    return size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=parse_size, default=SIZES)
    parser.add_argument("--themes", nargs="+", choices=("light", "dark"), default=("light", "dark"))
    parser.add_argument("--sidebars", nargs="+", type=int, choices=(216, 64), default=(216, 64))
    parser.add_argument("--scales", nargs="+", type=float, choices=(1.0, 1.5, 2.0), default=(1.0, 1.5, 2.0))
    parser.add_argument("--check-only", action="store_true", help="Check geometry/state without scene PNG captures")
    parser.add_argument("--native-desktop", action="store_true", help="Explicit opt-in: also capture native desktop-first window ROIs")
    parser.add_argument("--output", type=Path, default=VISUAL / datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    parser.add_argument("--timeout", type=int, default=65)
    parser.add_argument("--child-case", help=argparse.SUPPRESS)
    parser.add_argument("--native-child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        args.output = safe_output(args.output)
    except ValueError as exc:
        parser.error(str(exc))
    if (args.native_desktop or args.native_child) and os.name != "nt":
        parser.error("Native desktop capture requires Windows")
    if args.child_case:
        case = json.loads(args.child_case)
        if case not in build_cases():
            parser.error("Invalid child matrix case")
        expected = child_environment(case["scale"], native=args.native_child)
        if any(os.environ.get(key) != expected[key] for key in ("QT_SCALE_FACTOR", "QT_QPA_PLATFORM")):
            parser.error("Child must be launched with explicit, isolated Qt platform/scale environment")
        report = exercise_case(case, args.output, native=args.native_child, check_only=args.check_only)
        return 1 if report["status"] == "failed" else 0
    return run_matrix(args)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
