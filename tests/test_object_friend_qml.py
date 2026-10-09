"""C friend-workspace behavior with real controllers and isolated settings.

Only synthetic imported records are used. The task/agent objects below never
connect to WeChat or launch automation.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest
from PySide6.QtCore import (
    QObject, QPoint, Property, QSettings, QUrl, Signal, Slot, Qt,
    qInstallMessageHandler,
)
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QInputMethodEvent
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from app.controllers import FriendController
from app.friend_import import load_friend_records


ROOT = Path(__file__).resolve().parents[1]


class OfflineTask(QObject):
    activeChanged = Signal()
    riskChanged = Signal()

    def __init__(self):
        super().__init__()
        self._active = False
        self.starts = 0
        self.risk_id = ""

    @Property(bool, notify=activeChanged)
    def active(self):
        return self._active

    def set_active(self, value):
        self._active = value
        self.activeChanged.emit()

    @Property(str, constant=True)
    def kind(self):
        return ""

    @Property(str, constant=True)
    def error(self):
        return ""

    @Property(bool, constant=True)
    def acceptanceEnabled(self):
        return False

    @Property(str, notify=riskChanged)
    def riskStopItemId(self):
        return self.risk_id

    @Property(int, notify=riskChanged)
    def riskStopModelRow(self):
        return 1 if self.risk_id else -1

    @Property(str, constant=True)
    def riskStopKind(self):
        return "friend_frequency"

    @Slot(result=bool)
    def startFriends(self):
        self.starts += 1
        return True


class OfflineAgent(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.available = True

    @Property(bool, notify=changed)
    def canStartTask(self):
        return self.available

    @Property(bool, notify=changed)
    def friendSubmitEnabled(self):
        return self.available

    @Property(bool, constant=True)
    def automationReady(self):
        return True


class OfflineContacts(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._busy = False

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy


class OfflineApp(QObject):
    def __init__(self, friends, task, agent, contacts):
        super().__init__()
        self._friends, self._task = friends, task
        self._agent, self._contacts = agent, contacts

    @Property(QObject, constant=True)
    def friends(self):
        return self._friends

    @Property(QObject, constant=True)
    def task(self):
        return self._task

    @Property(QObject, constant=True)
    def agent(self):
        return self._agent

    @Property(QObject, constant=True)
    def contacts(self):
        return self._contacts


def _find_visual(item, name, row=None):
    if item.objectName() == name and (row is None or item.property("modelRow") == row):
        return item
    for child in item.childItems():
        found = _find_visual(child, name, row)
        if found is not None:
            return found
    return None


def exercise(scenario):
    messages = []
    qInstallMessageHandler(lambda kind, context, message: messages.append(message))
    app = QGuiApplication([])
    if os.name == "nt":
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
        app.setFont(QFont("Microsoft YaHei UI", 10))
    with tempfile.TemporaryDirectory() as directory:
        settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
        friends = FriendController(settings)
        friends.model.replace_records(load_friend_records([
            ["姓名", "账号"], *[[f"Student{i}", f"offline_{i}"] for i in range(120)]
        ]))
        task, agent, contacts = OfflineTask(), OfflineAgent(), OfflineContacts()
        backend = OfflineApp(friends, task, agent, contacts)
        view = QQuickView()
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.setInitialProperties({"appBackend": backend})
        view.setSource(QUrl.fromLocalFile(str(ROOT / "qml/components/FriendWorkspace.qml")))
        assert view.status() == QQuickView.Ready, [error.toString() for error in view.errors()]
        view.resize(960, 680)
        view.show()
        QTest.qWait(150)
        root = view.rootObject()

        def item(name):
            found = root.findChild(QObject, name)
            assert found is not None, f"missing live QML control: {name}"
            return found

        table = item("friendImportTable")

        def field(name, row=0):
            found = _find_visual(table.property("contentItem"), name, row)
            assert found is not None, (name, row)
            return found

        def click(control):
            point = control.mapToScene(QPoint(round(control.width() / 2), round(control.height() / 2)))
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(round(point.x()), round(point.y())))
            QTest.qWait(70)

        def replace(control, value):
            control.forceActiveFocus()
            QTest.keyClick(view, Qt.Key_A, Qt.ControlModifier)
            QTest.keyClick(view, Qt.Key_Backspace)
            for character in value:
                QTest.keyClick(view, getattr(Qt, f"Key_{character.upper()}"))
            QTest.qWait(30)

        def open_range():
            popup = item("friendRangePopup")
            click(item("friendRangeToggleButton"))
            assert popup.property("visible") is True
            return popup

        def select_range(start, end):
            item("friendRangeStart").setProperty("text", str(start))
            item("friendRangeEnd").setProperty("text", str(end))
            click(item("selectFriendRangeButton"))

        def expand_content():
            click(item("friendContentToggleButton"))
            assert root.property("contentExpanded") is True

        if scenario == "layout":
            assert item("friendHeader").height() == 80, "C header must be 80px"
            assert root.property("contentExpanded") is False, "application content defaults collapsed"
            assert not item("friendComposePanel").property("visible")
            assert item("friendComposeSummary").height() == 40
            assert item("friendTools").height() == 56
            assert table.height() >= 6 * 40 + 10, "six complete rows plus scrollbar at 960x680"
            assert root.property("tableRowHeight") == 40
            assert field("friendNameField").property("font").pixelSize() == 14
            assert item("friendPageTitle").property("font").pixelSize() == 20
            assert root.property("tableContentWidth") == 1158
            assert item("friendTableHeaderContent").width() == 1158
            base_widths = [44, 60, 112, 186, 126, 240, 180, 110]
            html_widths = [1158 * width // sum(base_widths) for width in base_widths[:-1]]
            html_widths.append(1158 - sum(html_widths))
            header_columns = sorted(
                (column for column in item("friendTableHeaderContent").childItems()
                 if column.property("index") is not None),
                key=lambda column: column.property("index"),
            )
            assert [column.width() for column in header_columns] == html_widths, "all eight columns must match the C HTML proportions"
            assert all(column.width() >= minimum for column, minimum in zip(header_columns, base_widths))
            assert item("friendActionBar").y() + item("friendActionBar").height() == root.height()
            assert item("friendActionBar").height() == 56
            assert item("friendCurrentAccount").property("visible")
            assert "offline_0" in item("friendCurrentAccount").property("text")
            assert not item("friendRangeStart").property("visible")
            for width, height in ((744, 608), (1320, 640), (1320, 680), (1920, 680), (1320, 720), (1320, 721), (1320, 840)):
                view.resize(width, height)
                QTest.qWait(80)
                assert root.property("tableContentWidth") == max(1158, table.width())
                assert table.height() >= 6 * 40 + 10, "six complete rows after shell/navigation insets"
                assert item("friendActionBar").y() + item("friendActionBar").height() == height
                assert item("friendActionBar").height() == (56 if height <= 720 else 64), "footer must match the C short/common viewport heights"
                for name in ("friendRangeToggleButton", "friendContentToggleButton", "startFriendsButton"):
                    control = item(name)
                    position = control.mapToScene(QPoint(0, 0))
                    assert 0 <= position.x() and position.x() + control.width() <= width + 1
            expand_content()
            assert item("globalFriendGreetingField").property("visible")
            click(item("friendContentToggleButton"))
            assert root.property("contentExpanded") is False
        elif scenario == "range_success":
            popup = open_range()
            assert popup.property("modal") is True and popup.property("focus") is True
            assert popup.property("width") == 560
            assert popup.property("x") + popup.property("width") == root.width() - 24
            assert popup.property("y") == 96
            select_range(2, 5)
            assert friends.model.selectedCount == 4
            assert not popup.property("visible"), "successful selection must close the panel"
            assert [i for i in range(120) if friends.model.record_at(i).selected] == [1, 2, 3, 4]
            open_range()
            assert item("friendRangeStart").property("text") == "2"
            assert item("friendRangeEnd").property("text") == "5"
            click(item("clearFriendSelectionButton"))
            assert friends.model.selectedCount == 0
            QTest.keyClick(view, Qt.Key_Escape)
            QTest.qWait(70)
            assert not popup.property("visible")
        elif scenario == "range_errors":
            popup = open_range()
            for start, end in (("", 5), (5, 2), (0, 5), (1, 121), (1, 101)):
                select_range(start, end)
                assert friends.model.selectionError
                assert popup.property("visible"), "invalid selection must keep range controls open"
                feedback = item("friendRangeFeedback")
                assert feedback.property("text") == friends.model.selectionError
                assert not feedback.property("truncated"), "selection error must not be elided"
                assert feedback.height() >= feedback.property("contentHeight")
                assert friends.model.selectedCount == 0
                screenshot_dir = os.environ.get("OBJECT_FRIEND_SCREENSHOT_DIR")
                if screenshot_dir and (start, end) == (1, 101):
                    assert view.grabWindow().save(str(Path(screenshot_dir) / "friend-range-error-open-960.png"))
            item("friendRangeEnd").setProperty("text", "3")
            replace(item("friendRangeStart"), "1")
            QTest.keyClick(view, Qt.Key_Return)
            QTest.qWait(70)
            assert friends.model.selectedCount == 3 and not popup.property("visible")
        elif scenario == "range_dedup":
            friends.batchLimit = 10
            friends.model.setCell(1, "account", "offline_0")
            friends.model.setCell(2, "account", "")
            popup = open_range()
            select_range(1, 12)
            assert friends.model.selectedCount == 10, "invalid/duplicate rows do not consume the cap"
            assert not friends.model.record_at(1).selected and not friends.model.record_at(2).selected
            open_range()
            select_range(1, 13)
            assert popup.property("visible") and friends.model.selectedCount == 10
            select_range(2, 3)
            assert popup.property("visible") and friends.model.selectedCount == 10
            assert friends.model.selectionError == "\u8be5\u533a\u95f4\u6ca1\u6709\u6709\u6548\u8bb0\u5f55"
        elif scenario in ("row7_draft", "row7_suffix", "row7_ime"):
            view.resize(744, 608)
            QTest.qWait(150)
            assert friends.model.setSelected(7, True)
            suffix_mode = scenario == "row7_suffix"
            editor = field("friendRelationshipSelector" if suffix_mode else "friendNameField", 7)
            position = editor.mapToScene(QPoint(20, 15))
            table_top = table.mapToScene(QPoint(0, 0)).y()
            assert table_top <= position.y() < table_top + table.height()
            QTest.mouseDClick(view, Qt.LeftButton, Qt.NoModifier,
                             QPoint(round(position.x()), round(position.y())))
            QTest.qWait(50)
            input_item = editor.property("contentItem") if suffix_mode else editor
            replace(input_item, "guardian" if suffix_mode else "draft")
            assert root.property("activeCellEditor") == editor
            if scenario == "row7_ime":
                preedit = QInputMethodEvent("compose", [
                    QInputMethodEvent.Attribute(QInputMethodEvent.Cursor, 3, 1, None),
                ])
                QGuiApplication.sendEvent(view, preedit)
                assert input_item.property("inputMethodComposing") is True
                assert input_item.property("preeditText") == "compose"
            else:
                input_item.select(1, 4)
                assert input_item.property("selectedText") == ("uar" if suffix_mode else "raf")
            cursor = input_item.property("cursorPosition")
            selection = (input_item.property("selectionStart"), input_item.property("selectionEnd"))
            ime_caret = input_item.property("cursorRectangle")
            focus_losses = []
            input_item.activeFocusChanged.connect(
                lambda: focus_losses.append(True) if not input_item.property("activeFocus") else None
            )

            def assert_row7_draft():
                record = friends.model.record_at(7)
                assert record.name == "Student7", "viewport reflow must not commit the row-7 draft"
                assert record.relationship is None, "viewport reflow must not commit the row-7 suffix"
                assert record.selected, "viewport reflow must preserve record selection"
                assert root.property("activeCellEditor") == editor, "keep the original active editor"
                assert editor.property("editing") is True
                assert input_item.property("activeFocus") is True
                assert not focus_losses, "reflow must not interrupt the focused editor"
                assert input_item.property("text") == ("guardian" if suffix_mode else "draft")
                assert input_item.property("cursorPosition") == cursor
                assert (input_item.property("selectionStart"), input_item.property("selectionEnd")) == selection
                if scenario == "row7_ime":
                    assert input_item.property("inputMethodComposing") is True
                    assert input_item.property("preeditText") == "compose", "layout must not reset IME preedit"
                    assert input_item.property("cursorRectangle") == ime_caret, "keep the preedit caret"

            expand_content()
            QTest.qWait(200)
            assert_row7_draft()
            for width, height in ((760, 568), (744, 608)):
                view.resize(width, height)
                QTest.qWait(150)
                assert_row7_draft()
            click(item("friendContentToggleButton"))
            QTest.qWait(200)
            assert root.property("contentExpanded") is False
            assert_row7_draft()
            expand_content()
            QTest.qWait(200)
            assert_row7_draft()
            if scenario == "row7_ime":
                commit = QInputMethodEvent()
                commit.setCommitString("composed")
                QGuiApplication.sendEvent(view, commit)
                assert input_item.property("inputMethodComposing") is False
                assert friends.model.record_at(7).name == "Student7"
            click(item("globalFriendGreetingField"))
            record = friends.model.record_at(7)
            assert (record.relationship if suffix_mode else record.name) == (
                "guardian" if suffix_mode else "draftcomposed" if scenario == "row7_ime" else "draft"
            ), "a real user blur must still commit after reflow"
            assert root.property("activeCellEditor") is None
            assert task.starts == 0
        elif scenario == "cell_draft":
            expand_content()
            name = field("friendNameField")
            name.beginEdit()
            replace(name, "draft")
            root.setProperty("contentExpanded", False)
            QTest.qWait(100)
            assert friends.model.record_at(0).name == "Student0", "layout collapse must not commit"
            assert name.property("editing") and name.property("text") == "draft"
            assert task.starts == 0
            expand_content()
            assert name.property("text") == "draft" and friends.model.record_at(0).name == "Student0"
            name.forceActiveFocus()
            QTest.keyClick(view, Qt.Key_Return)
            QTest.qWait(70)
            assert friends.model.record_at(0).name == "draft"
        elif scenario == "suffix_draft":
            expand_content()
            suffix = item("globalRelationshipSelector")
            original = friends.defaultRelationship
            replace(suffix.property("contentItem"), "guardian")
            root.setProperty("contentExpanded", False)
            QTest.qWait(150)
            assert friends.defaultRelationship == original, "programmatic layout blur must not save suffix"
            expand_content()
            assert suffix.property("editText") == "guardian", "collapse must preserve custom suffix draft"
            suffix.property("contentItem").forceActiveFocus()
            QTest.keyClick(view, Qt.Key_Return)
            QTest.qWait(80)
            assert friends.defaultRelationship == "guardian"
            settings.sync()
            assert settings.value("friends/defaultRelationship") == "guardian"
        elif scenario == "cell_suffix_layout":
            expand_content()
            suffix = field("friendRelationshipSelector")
            suffix.beginEdit()
            replace(suffix.property("contentItem"), "guardian")
            click(item("friendContentToggleButton"))
            assert friends.model.record_at(0).relationship is None
            assert suffix.property("editing") and suffix.property("editText") == "guardian"
            suffix.property("contentItem").forceActiveFocus()
            QTest.keyClick(view, Qt.Key_Return)
            QTest.qWait(80)
            assert friends.model.record_at(0).relationship == "guardian"
        elif scenario == "explicit_blur":
            expand_content()
            greeting = field("friendGreetingField")
            greeting.beginEdit()
            replace(greeting, "hello")
            assert friends.model.record_at(0).greeting == ""
            click(item("globalFriendGreetingField"))
            assert friends.model.record_at(0).greeting == "hello", "an intentional blur still saves"
            suffix = field("friendRelationshipSelector")
            suffix.beginEdit()
            replace(suffix.property("contentItem"), "")
            click(item("globalFriendGreetingField"))
            assert friends.model.record_at(0).relationship == "", "empty suffix is explicit none"
            suffix.beginEdit()
            replace(suffix.property("contentItem"), "guardian")
            QTest.keyClick(view, Qt.Key_Escape)
            QTest.qWait(70)
            assert friends.model.record_at(0).relationship == "" and not suffix.property("editing")
        elif scenario == "workspace_hide":
            name = field("friendNameField")
            name.beginEdit()
            replace(name, "draft")
            root.setVisible(False)
            root.forceActiveFocus()
            QTest.qWait(100)
            assert friends.model.record_at(0).name == "Student0", "programmatic hiding must not save a draft"
            root.setVisible(True)
            QTest.qWait(80)
            assert name.property("editing") and name.property("text") == "draft"
            name.forceActiveFocus()
            QTest.keyClick(view, Qt.Key_Return)
            QTest.qWait(70)
            assert friends.model.record_at(0).name == "draft"
        elif scenario == "submit_draft":
            assert friends.model.selectRange(1, 1)
            expand_content()
            suffix = field("friendRelationshipSelector")
            suffix.beginEdit()
            replace(suffix.property("contentItem"), "guardian")
            root.setProperty("contentExpanded", False)
            root.requestFriendStart()
            QTest.qWait(80)
            assert friends.model.record_at(0).relationship == "guardian", "explicit start must commit before confirmation even during reflow"
            assert item("friendSubmitConfirmDialog").property("visible") and task.starts == 0
            click(item("friendSubmitCancelButton"))
            assert task.starts == 0
        elif scenario == "preview_priority":
            expand_content()
            friends.defaultGreeting = "{\u79f0\u547c} hello"
            friends.defaultRelationship = "Guardian"
            friends.model.setCell(0, "greeting", "{\u59d3\u540d} row")
            friends.model.setCell(0, "relationship", "\u65e0")
            QTest.qWait(80)
            assert item("friendPreviewGreeting").property("text") == friends.model.preview(0)["greeting"] == "Student0 row"
            assert item("friendPreviewRemark").property("text") == "Student0"
            click(item("friendContentToggleButton"))
            friends.defaultGreeting = "global"
            QTest.qWait(70)
            assert friends.model.preview(0)["greeting"] == "Student0 row"
            expand_content()
            assert item("globalFriendGreetingField").property("text") == "global"
            friends.model.setCell(0, "greeting", "")
            replace(item("globalFriendGreetingField"), "hello")
            assert friends.defaultGreeting == "hello"
            click(item("insertAddressPlaceholder"))
            assert "{\u79f0\u547c}" in friends.defaultGreeting
            assert friends.model.selectRange(1, 1)
            assert friends.build_items()[0]["greeting"] == friends.model.preview(0)["greeting"]
            replace(item("globalFriendGreetingField"), "")
            assert friends.build_items()[0]["greeting"] is None
            settings.sync()
            assert settings.value("friends/defaultGreeting") == ""
        elif scenario == "long_preview":
            friends.defaultGreeting = "Long greeting " * 100
            QTest.qWait(70)
            assert root.property("contentExpanded") is False
            click(item("friendFullPreviewButton"))
            assert item("friendPreviewDialog").property("visible")
            full = item("friendFullPreviewText")
            assert friends.model.preview(0)["greeting"] in full.property("text")
            assert full.property("contentHeight") > full.height() or full.height() > 200
            click(item("friendPreviewCloseButton"))
            assert not item("friendPreviewDialog").property("visible")
        elif scenario == "row_states":
            name = field("friendNameField")
            row = name.parentItem().parentItem()
            current_color = row.property("color")
            row2 = field("friendNameField", 1).parentItem().parentItem()
            neutral = row2.property("color")
            assert current_color == neutral, "locating a row should not imply checked/error/risk"
            marker = next(child for child in row.childItems() if child.width() == 3)
            row_number = name.parentItem().childItems()[1]
            assert marker.property("color") == row_number.property("color"), "location uses neutral ink, not the action accent"
            assert friends.model.setSelected(0, True)
            QTest.qWait(70)
            checked_color = row.property("color")
            assert checked_color != current_color, "check state needs a neutral selection wash"
            friends.model.setCell(1, "account", "")
            QTest.qWait(70)
            error_color = row2.property("color")
            assert error_color not in (current_color, checked_color)
            task.risk_id = friends.model.record_at(1).item_id
            task.riskChanged.emit()
            QTest.qWait(70)
            assert row2.property("color") not in (current_color, checked_color, error_color), "risk is distinct from validation error"
        elif scenario == "safety":
            assert friends.model.selectRange(1, 2)
            QTest.qWait(70)
            assert item("startFriendsButton").property("enabled")
            warnings = [control for control in root.findChildren(QQuickItem)
                        if control.property("text") == "\u5b9e\u9645\u63d0\u4ea4\uff0c\u65e0\u6cd5\u64a4\u56de"]
            assert warnings and warnings[0].property("visible") and not warnings[0].property("truncated")
            click(item("startFriendsButton"))
            assert task.starts == 0 and item("friendSubmitConfirmDialog").property("visible")
            assert "\u65e0\u6cd5\u64a4\u56de" in item("friendSubmitConfirmDialog").property("message")
            click(item("friendSubmitCancelButton"))
            assert task.starts == 0
            click(item("startFriendsButton"))
            click(item("friendSubmitConfirmButton"))
            assert task.starts == 1, "real submit still needs explicit confirmation"
            popup = open_range()
            task.set_active(True)
            friends.set_batch_limit_locked(True)
            QTest.qWait(70)
            assert not popup.property("visible"), "locking closes the transient range editor"
            assert not item("friendRangeToggleButton").property("enabled")
            assert not item("selectFriendRangeButton").property("enabled")
            assert not item("startFriendsButton").property("enabled")
            root.requestFriendStart()
            root.confirmFriendSubmission()
            assert task.starts == 1
            assert not friends.model.selectRange(3, 4) and friends.model.selectedCount == 2
            task.set_active(False)
            friends.set_batch_limit_locked(False)
            contacts._busy = True
            contacts.changed.emit()
            QTest.qWait(70)
            assert not item("startFriendsButton").property("enabled")
            contacts._busy = False
            contacts.changed.emit()
            agent.available = False
            agent.changed.emit()
            QTest.qWait(70)
            assert not item("startFriendsButton").property("enabled")
        else:
            raise AssertionError(scenario)

        screenshot_dir = os.environ.get("OBJECT_FRIEND_SCREENSHOT_DIR")
        if screenshot_dir:
            for width, height in ((960, 680), (1320, 820)):
                view.resize(width, height)
                QTest.qWait(100)
                assert view.grabWindow().save(str(Path(screenshot_dir) / f"friend-{scenario}-{width}.png"))
        view.hide()
        view.setSource(QUrl())
        app.processEvents()
        unexpected = [message for message in messages if any(word in message for word in (
            "ReferenceError", "TypeError", "Binding loop", "Cannot assign", "Unable to assign"
        ))]
        assert not unexpected, "\n".join(unexpected)


@pytest.mark.parametrize("scenario", [
    "layout", "range_success", "range_errors", "range_dedup", "cell_draft",
    "row7_draft", "row7_suffix", "row7_ime",
    "suffix_draft", "cell_suffix_layout", "explicit_blur", "workspace_hide", "submit_draft", "preview_priority", "long_preview",
    "row_states", "safety",
])
def test_object_friend_live_qml(scenario):
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), scenario], cwd=ROOT,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
             "QT_QPA_FONTDIR": "C:/Windows/Fonts" if os.name == "nt" else "",
             "PYTHONPATH": str(ROOT)},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
    )
    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__":
    exercise(sys.argv[1])
