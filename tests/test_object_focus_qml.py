"""Actual App focus regressions with real controllers and no native automation.

Each scenario runs in its own offscreen process with temporary QSettings.
Agent RPC, process startup, and contact reading are forbidden; discovery is
replaced before App.qml loads. No window capture or real WeChat is used.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest


ROOT = Path(__file__).resolve().parents[1]


def exercise(scenario):
    from PySide6.QtCore import QObject, QPointF, QSettings, QUrl, Qt
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest

    from app.backend import BackendController
    from app.friend_import import load_friend_records
    from tests.test_v3_controllers import FakeAgentClient

    app = QGuiApplication([])
    if os.name == "nt":
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
        app.setFont(QFont("Microsoft YaHei UI", 10))

    forbidden_operations = []

    def forbidden(*args, **kwargs):
        forbidden_operations.append((args, kwargs))
        raise AssertionError("Focus tests must not start automation or issue business RPC")

    with tempfile.TemporaryDirectory() as directory:
        settings = QSettings(str(Path(directory) / "focus.ini"), QSettings.IniFormat)
        client = FakeAgentClient()
        client.call = client.start = client.restart = forbidden
        backend = BackendController(
            settings=settings, agent_client=client, worker_factory=forbidden,
        )
        backend.contacts._discover = lambda *_: []
        backend.contacts._reader.start = forbidden
        backend.message.recipientsText = "Alice\nBob"
        backend.message.templateText = "Draft message"
        backend.friends.model.replace_records(load_friend_records([
            ["\u59d3\u540d", "\u8d26\u53f7"],
            *[[f"Student{i}", f"offline_{i}"] for i in range(50)],
        ]))

        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
        engine.rootContext().setContextProperty("testBackend", backend)
        engine.loadData(b'''import QtQuick
import QtQuick.Controls.Basic
import "qml"
ApplicationWindow {
    width: 1320; height: 780; visible: true
    App { anchors.fill: parent; appBackend: testBackend }
}''', QUrl.fromLocalFile(str(ROOT / "object-focus-test.qml")))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        assert isinstance(window, QQuickWindow)
        window.requestActivate()
        QTest.qWait(200)
        assert window.isActive(), "Fixture must activate the offscreen window before keyboard input"

        def find(name, row=None):
            pending = [window.contentItem()]
            matches = []
            while pending:
                item = pending.pop()
                pending.extend(item.childItems())
                if item.objectName() == name and (row is None or item.property("modelRow") == row):
                    matches.append(item)
            visible = next((item for item in matches if item.isVisible()), None)
            found = visible or (matches[0] if matches else None)
            if found is None and row is None:
                found = window.findChild(QObject, name)
            assert found is not None, f"Missing actual App control: {name}, row={row}"
            return found

        def click(name, double=False):
            item = find(name) if isinstance(name, str) else name
            assert item.isVisible() and item.isEnabled(), item.objectName()
            point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
            assert 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), point
            method = QTest.mouseDClick if double else QTest.mouseClick
            method(window, Qt.LeftButton, Qt.NoModifier, point.toPoint())
            QTest.qWait(100)

        def select(editor, start, end):
            expression = QQmlExpression(
                engine.contextForObject(editor), editor, f"select({start}, {end})",
            )
            expression.evaluate()
            assert not expression.hasError(), expression.error().toString()
            assert (editor.property("selectionStart"), editor.property("selectionEnd")) == (start, end)

        def active_name():
            item = window.activeFocusItem()
            return None if item is None else item.objectName() or item.metaObject().className()

        def escape():
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.qWait(100)

        root = find("appRoot")
        recipients = find("messageRecipientsPanel")
        preview = find("messagePreviewPanel")
        try:
            if scenario in ("resize_recipients", "resize_preview"):
                if scenario == "resize_recipients":
                    # The default-wide state is not an explicit-open preference.
                    click("messageRecipientsToggleButton")
                    click("messageRecipientsToggleButton")
                    panel = recipients
                else:
                    click("messagePreviewToggleButton")
                    panel = preview
                assert panel.property("preferredOpen") == 1
                assert panel.property("docked")

                editor = find("messageTemplateInput")
                click(editor)
                QTest.keyClick(window, Qt.Key_End, Qt.ControlModifier)
                QTest.keyClick(window, Qt.Key_X)
                select(editor, 2, 7)
                QTest.qWait(50)
                assert editor.hasActiveFocus()
                assert backend.message.templateText == "Draft messagex"
                assert editor.property("canUndo")
                focus_losses = []
                editor.activeFocusChanged.connect(
                    lambda: focus_losses.append(active_name()) if not editor.hasActiveFocus() else None
                )

                for width, popup in ((960, True), (1320, False)):
                    window.setWidth(width)
                    QTest.qWait(150)
                    assert panel.property("popupVisible") is popup
                    assert editor.hasActiveFocus(), (
                        f"{scenario}: resize to {width} stole central focus: {active_name()}"
                    )
                    assert not focus_losses, f"Resize interrupted central focus: {focus_losses}"
                    assert find("messageTemplateInput") is editor
                    assert editor.property("text") == "Draft messagex"
                    assert editor.property("cursorPosition") == 7
                    assert (editor.property("selectionStart"), editor.property("selectionEnd")) == (2, 7)
                    assert editor.property("canUndo"), "Responsive reparenting must preserve undo history"
                    assert backend.message.recipientsText == "Alice\nBob"

                QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
                QTest.qWait(50)
                assert backend.message.templateText == "Draft message", "Undo must target the central draft"

            elif scenario == "sidebar_navigation":
                window.setWidth(960)
                QTest.qWait(100)
                click("sidebarCollapseButton")
                assert backend.settings.sidebarCollapsed
                assert find("workspaceSidebar").width() == 64
                click("messagePreviewToggleButton")
                assert preview.property("popupVisible")
                click("sidebarCollapseButton")
                assert not backend.settings.sidebarCollapsed
                assert find("workspaceSidebar").width() == 216
                assert preview.property("popupVisible")
                click("friendWorkspaceTab")
                assert root.property("workspaceIndex") == 1, "Stale scrim intercepted real sidebar navigation"
                assert preview.property("preferredOpen") == 1, "Page hiding must preserve explicit-open state"
                assert not preview.property("popupVisible")
                click("messageWorkspaceTab")
                assert root.property("workspaceIndex") == 0
                assert preview.property("popupVisible"), "Returning to the page must restore its open panel"

            elif scenario == "stacked_escape":
                window.setWidth(960)
                QTest.qWait(100)
                click("messageRecipientsToggleButton")
                click("messagePreviewToggleButton")
                assert recipients.property("popupVisible") and preview.property("popupVisible")
                escape()
                assert not preview.property("popupVisible"), "First Escape must close the topmost preview"
                assert recipients.property("popupVisible"), "First Escape must not close both panels"
                escape()
                assert not recipients.property("popupVisible"), (
                    f"Second Escape must close the remaining recipients panel; focus={active_name()}"
                )
                assert recipients.property("preferredOpen") == 0
                assert preview.property("preferredOpen") == 0
                assert backend.message.recipientsText == "Alice\nBob"

            elif scenario == "friend_navigation":
                click("friendWorkspaceTab")
                assert root.property("workspaceIndex") == 1
                assert backend.friends.model.setSelected(7, True)
                editor = find("friendNameField", 7)
                click(editor, double=True)
                assert editor.property("editing"), "Fixture double-click must activate the row-7 editor"
                QTest.keyClick(window, Qt.Key_End)
                QTest.keyClick(window, Qt.Key_X)
                select(editor, 1, 4)
                QTest.qWait(50)
                assert editor.property("text") == "Student7x"
                assert editor.property("canUndo")
                assert backend.friends.model.record_at(7).name == "Student7"

                click("messageWorkspaceTab")
                assert root.property("workspaceIndex") == 0
                click("friendWorkspaceTab")
                assert root.property("workspaceIndex") == 1
                returned = find("friendNameField", 7)
                record = backend.friends.model.record_at(7)
                state = {
                    "model": record.name,
                    "rowSelected": record.selected,
                    "text": returned.property("text"),
                    "editing": returned.property("editing"),
                    "selection": (returned.property("selectionStart"), returned.property("selectionEnd")),
                    "cursor": returned.property("cursorPosition"),
                    "canUndo": returned.property("canUndo"),
                    "activeFocus": returned.hasActiveFocus(),
                }
                assert state == {
                    "model": "Student7", "rowSelected": True, "text": "Student7x",
                    "editing": True, "selection": (1, 4), "cursor": 4,
                    "canUndo": True, "activeFocus": True,
                }, f"Actual sidebar page switch must retain the uncommitted row-7 draft: {state}"
                QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
                QTest.qWait(50)
                assert returned.property("text") == "Student7", "Undo must survive the actual page round trip"
                assert backend.friends.model.record_at(7).name == "Student7"
                assert returned.property("editing")

            else:
                raise AssertionError(f"Unknown focus scenario: {scenario}")
            assert not warnings, warnings
            print(f"PASS {scenario}: actual App, real controllers, no automation")
        finally:
            window.close()
            backend.shutdown()
            engine.deleteLater()
            app.processEvents()
            assert not forbidden_operations, forbidden_operations
            assert not client.calls, "Focus and navigation must not issue business RPC"


def run_scenario(scenario):
    result = subprocess.run(
        [sys.executable, "-B", __file__, scenario],
        cwd=ROOT,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
            "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
            "QT_SCALE_FACTOR": "1", "WECHAT_COURIER_DEMO": "0",
            "WECHAT_COURIER_ACCEPTANCE": "0",
        },
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
    )
    assert result.returncode == 0, f"{scenario}\n{result.stdout}{result.stderr}"


@pytest.mark.parametrize("panel", ["recipients", "preview"])
def test_app_explicit_panel_resize_preserves_central_focus_selection_undo(panel):
    run_scenario(f"resize_{panel}")


def test_app_sidebar_expansion_does_not_block_navigation():
    run_scenario("sidebar_navigation")


def test_app_stacked_panels_close_with_successive_escape():
    run_scenario("stacked_escape")


def test_app_friend_row7_navigation_preserves_draft_selection_undo():
    run_scenario("friend_navigation")


if __name__ == "__main__":
    exercise(sys.argv[1])
