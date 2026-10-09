"""Exercise the C contact workspace with inert contacts, never native clients."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest


ROOT = Path(__file__).resolve().parents[1]


def qml_environment():
    return {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "QT_QUICK_BACKEND": "software",
        **({"QT_QPA_FONTDIR": "C:/Windows/Fonts"} if os.name == "nt" else {}),
    }


@pytest.mark.qml
def test_object_contact_layout():
    pytest.importorskip("PySide6.QtQuickTest")
    with tempfile.TemporaryDirectory(prefix="object-contact-qml-") as directory:
        output = Path(directory) / "results.txt"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tests" / "run_qml_tests.py"),
                "--pyside-runner",
                "-input",
                str(ROOT / "tests" / "qml" / "tst_ObjectContactLayout.qml"),
                "-o",
                f"{output},txt",
            ],
            cwd=ROOT,
            env=qml_environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        report = output.read_text(encoding="utf-8", errors="replace") if output.exists() else ""
    assert result.returncode == 0, report + result.stdout + result.stderr


def exercise_real_contacts(scenario):
    """Keep the controller/model/export real; replace only discovery and reader I/O."""
    import json
    import time
    from unittest.mock import patch

    from PySide6.QtCore import QMetaObject, QObject, QPointF, QSettings, Qt, QUrl
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QSignalSpy, QTest

    from app.contacts.controller import ContactController
    from tests.test_contact_controller import FakeReader, finish

    app = QGuiApplication([])
    if os.name == "nt":
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyhbd.ttc")
        app.setFont(QFont("Microsoft YaHei UI"))
    with tempfile.TemporaryDirectory(prefix="object-contact-controller-") as directory:
        path = Path(directory)
        reader = FakeReader()
        blocked = {"value": False}
        discoveries = []
        accounts = [
            {"accountId": "fixture_a", "label": "<b>Fixture A</b>",
             "directory": str(path / "a"), "contactDb": str(path / "a" / "contact.db")},
            {"accountId": "fixture_b", "label": "Fixture B",
             "directory": str(path / "b"), "contactDb": str(path / "b" / "contact.db")},
        ]

        def discover(source):
            discoveries.append(source)
            return [dict(account) for account in accounts]

        controller = ContactController(
            QSettings(str(path / "settings.ini"), QSettings.IniFormat),
            reader=reader,
            discover=discover,
            operation_blocked=lambda: blocked["value"],
        )
        controller.refreshAccounts()
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
        engine.rootContext().setContextProperty("fixtureContacts", controller)
        engine.loadData(b'''import QtQuick
import QtQuick.Controls.Basic
import "qml/components"
import "qml/theme"
ApplicationWindow {
    width: 1104; height: 780; visible: true
    color: WxTheme.clBgPrimary
    QtObject { id: fixtureBackend; property var contacts: fixtureContacts }
    ContactWorkspace { anchors.fill: parent; appBackend: fixtureBackend }
}''', QUrl.fromLocalFile(str(ROOT / "object-contact-fixture.qml")))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        QTest.qWait(100)

        def find(name):
            item = window.findChild(QObject, name)

            def walk(parent):
                if parent.objectName() == name:
                    return parent
                for child in parent.childItems():
                    found = walk(child)
                    if found is not None:
                        return found
                return None

            if item is None:
                item = walk(window.contentItem())
            assert item is not None, f"Missing contact control: {name}"
            return item

        def click(name, double=False):
            item = find(name)
            assert isinstance(item, QQuickItem) and item.isVisible() and item.isEnabled(), name
            point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
            if double:
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                QTest.mouseDClick(window, Qt.LeftButton, pos=point)
                QTest.mouseRelease(window, Qt.LeftButton, pos=point)
            else:
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
            QTest.qWait(60)

        def wait_idle():
            deadline = time.monotonic() + 5
            while controller.busy and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(.01)
            assert not controller.busy
            QTest.qWait(60)

        def load_fixture():
            click("contactReadButton")
            assert controller.busy and not find("contactAccountSelector").isEnabled()
            finish(controller, reader, [
                {"username": "fixture_a", "nick_name": "Alpha", "category": "friend"},
                {"username": "fixture_b", "nick_name": "Bravo", "category": "friend"},
                {"username": "filehelper", "nick_name": "Helper", "category": "system"},
            ])
            wait_idle()
            assert controller.totalCount == 3 and controller.visibleCount == 2
            assert find("contactCountLabel").property("text") == "2 / 3"

        try:
            pane = find("contactAccountPane")
            selector = find("contactAccountSelector")
            assert pane.property("docked") and pane.width() == 228
            assert find("contactAccountLabel-0").property("text") == accounts[0]["label"]
            assert find("contactAccountId-0").property("text") == "fixture_a"
            assert not reader.calls
            if scenario == "selection_retention":
                click("contactAccountItem-1")
                assert controller.selectedAccountId == "fixture_b"
                assert selector.property("currentIndex") == 1
                assert controller.sourceDirectory == str(path / "b")
                click("contactRefreshButton")
                assert len(discoveries) == 2 and not reader.calls
                load_fixture()
                click("contactSpecialCheckBox")
                assert controller.includeSpecial and controller.visibleCount == 3
                search = find("contactSearchField")
                click("contactSearchField")
                search.forceActiveFocus()
                window.requestActivate()
                QTest.qWait(40)
                for character in "alpha":
                    QTest.keyClick(window, Qt.Key(ord(character.upper())),
                                   Qt.ShiftModifier if character.isupper() else Qt.NoModifier)
                QTest.qWait(80)
                assert controller.keyword == "alpha" and controller.visibleCount == 1, (
                    controller.keyword, controller.visibleCount, search.property("text"), search.hasActiveFocus())
                snapshot = controller.model.snapshot()
                table = find("contactTable")
                click("contactAccountToggleButton")
                for width in (744, 999, 1000, 1320):
                    window.setWidth(width)
                    QTest.qWait(80)
                    assert not pane.property("expanded") and pane.width() == 0
                    assert find("contactAccountSelector") == selector
                    assert find("contactSearchField") == search
                    assert find("contactTable") == table
                    assert controller.model.snapshot() == snapshot
                    assert controller.keyword == "alpha" and controller.includeSpecial
                window.setWidth(744)
                QTest.qWait(60)
                click("contactAccountToggleButton")
                assert pane.property("popupVisible")
                assert find("contactAccountPanePopup").property("width") == 280
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(80)
                assert not pane.property("expanded")
                assert find("contactAccountToggleButton").hasActiveFocus()
                click("contactClearSearchButton")
                assert controller.keyword == "" and controller.visibleCount == 3
                click("contactHeader-0")
                assert controller.model.text(0, 0) == "Alpha"
                click("contactHeader-0")
                assert controller.model.text(0, 0) == "Helper"
                app.clipboard().setText("fixture marker")
                blocked["value"] = True
                controller.environmentChanged()
                QTest.qWait(40)
                click("contactCell-0-0", double=True)
                assert app.clipboard().text() == "fixture marker"
                assert not find("contactReadButton").isEnabled()
                assert not find("contactExportButton").isEnabled()
                assert find("contactSearchField").isEnabled()
                blocked["value"] = False
                controller.environmentChanged()
                QTest.qWait(40)
                click("contactCell-0-0", double=True)
                assert app.clipboard().text() == "Helper"
                retained = controller.model.snapshot()
                click("contactReadButton")
                assert controller.busy and controller.model.snapshot() == retained
                click("contactCancelButton")
                assert reader.cancelled and controller.busy
                finish(controller, reader, success=False, code="CANCELLED")
                wait_idle()
                assert controller.visibleCount == 3
                click("contactAccountToggleButton")
                click("contactAccountItem-0")
                assert controller.selectedAccountId == "fixture_a" and controller.totalCount == 0
                assert len(reader.calls) == 2
            elif scenario == "overwrite_delivery":
                assert controller.readContacts()
                finish(controller, reader, [
                    {"username": "fixture_a", "nick_name": "Alpha", "category": "friend"},
                ])
                workspace = find("contactWorkspace")
                dialog = find("contactOverwriteDialog")
                requests = QSignalSpy(controller.overwriteRequested)
                exports = QSignalSpy(controller.exportFinished)
                target = path / "fixture.json"
                target.write_text("original", encoding="utf-8")

                # Direct signal delivery has no mouse, animation or export-worker timing.
                def request_overwrite(expected_requests):
                    assert workspace.property("canExport")
                    assert not controller.exportContacts("json", str(target))
                    assert requests.count() == expected_requests
                    assert requests.at(expected_requests - 1)[0] == [str(target)]
                    assert workspace.property("hasOverwriteRequest"), "QML discarded the real overwrite payload"
                    assert dialog.property("visible"), "Delivered overwrite request did not open confirmation"
                    assert find("contactOverwriteConfirmButton").isEnabled()
                    assert not controller.busy and exports.count() == 0
                    assert target.read_text(encoding="utf-8") == "original"

                request_overwrite(1)
                assert QMetaObject.invokeMethod(dialog, "close")
                assert not dialog.property("visible") and not workspace.property("hasOverwriteRequest")
                assert QMetaObject.invokeMethod(dialog, "confirmed")
                assert not controller.busy and exports.count() == 0
                assert target.read_text(encoding="utf-8") == "original"

                request_overwrite(2)
                blocked["value"] = True
                controller.environmentChanged()
                assert not dialog.property("visible") and not workspace.property("hasOverwriteRequest")
                assert not find("contactOverwriteConfirmButton").isEnabled()
                assert QMetaObject.invokeMethod(dialog, "confirmed")
                assert not controller.busy and exports.count() == 0
                assert target.read_text(encoding="utf-8") == "original"

                blocked["value"] = False
                controller.environmentChanged()
                request_overwrite(3)
                assert controller.readContacts()
                assert controller.busy and not dialog.property("visible")
                assert not workspace.property("hasOverwriteRequest")
                assert QMetaObject.invokeMethod(dialog, "confirmed")
                assert controller.busy and exports.count() == 0
                assert target.read_text(encoding="utf-8") == "original"
                controller.cancel()
                assert reader.cancelled and controller.busy
                finish(controller, reader, success=False, code="CANCELLED")
                wait_idle()
                assert controller.visibleCount == 1 and not controller.lastExportPaths
            else:
                click("contactReadButton")
                finish(controller, reader, success=False, code="ACCESS_DENIED")
                wait_idle()
                assert controller.requiresElevation and len(reader.calls) == 1
                elevated = find("contactElevationButton")
                footer = find("contactFooter")
                assert elevated.isVisible() and elevated.mapToScene(QPointF()).y() >= footer.y()
                click("contactElevationButton")
                assert reader.calls[-1][2] is True and controller.busy
                assert not elevated.isEnabled()
                finish(controller, reader, [{"username": "fixture_a", "nick_name": "Alpha", "category": "friend"}])
                wait_idle()
                assert not elevated.isVisible()
                click("contactExportButton")
                assert find("contactExportConfirmDialog").property("opened")
                assert not find("contactSaveDialog").property("visible")
                click("contactExportCancelButton")
                assert not controller.lastExportPaths
                target = path / "fixture.json"
                target.write_text("original", encoding="utf-8")
                assert not controller.exportContacts("json", str(target))
                QTest.qWait(60)
                assert find("contactOverwriteDialog").property("visible"), (
                    controller.visibleCount, controller.busy, controller.operationBlocked,
                    find("contactWorkspace").property("canExport"), warnings)
                click("contactOverwriteCancelButton")
                assert target.read_text(encoding="utf-8") == "original"
                assert not controller.exportContacts("json", str(target))
                QTest.qWait(60)
                blocked["value"] = True
                controller.environmentChanged()
                QTest.qWait(60)
                assert not find("contactOverwriteDialog").property("visible")
                assert QMetaObject.invokeMethod(find("contactOverwriteDialog"), "confirmed")
                assert target.read_text(encoding="utf-8") == "original" and not controller.busy
                blocked["value"] = False
                controller.environmentChanged()
                assert not controller.exportContacts("json", str(target))
                QTest.qWait(60)
                click("contactOverwriteConfirmButton")
                wait_idle()
                assert json.loads(target.read_text(encoding="utf-8"))[0]["username"] == "fixture_a"
                assert controller.lastExportPaths == [str(target)]
                with patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as opened:
                    click("contactOpenExportFolderButton")
                    opened.assert_called_once_with(QUrl.fromLocalFile(str(path)))
                click("contactClearButton")
                assert controller.totalCount == 0 and not find("contactExportButton").isEnabled()
            assert not warnings, warnings
        finally:
            assert controller.close()
            window.close()
            engine.deleteLater()
            app.processEvents()


@pytest.mark.qml
@pytest.mark.parametrize("scenario", ["selection_retention", "permissions_export", "overwrite_delivery"])
def test_object_contact_real_controller(scenario):
    pytest.importorskip("PySide6.QtQuick")
    result = subprocess.run(
        [sys.executable, "-c",
         f"from tests.test_object_contact_qml import exercise_real_contacts; exercise_real_contacts({scenario!r})"],
        cwd=ROOT,
        env=qml_environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
