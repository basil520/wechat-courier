"""C-layout panels against real controllers, without a running automation Agent."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def exercise():
    from PySide6.QtCore import QObject, QMetaObject, QPointF, QUrl, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest
    from tests.test_v3_controllers import make_backend

    app = QGuiApplication([])
    with tempfile.TemporaryDirectory() as directory:
        backend, client = make_backend(Path(directory))
        backend.message.recipientsText = "Alice\nBob"
        backend.message.templateText = "Hello {name}"
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        engine.rootContext().setContextProperty("testBackend", backend)
        engine.loadData(b'''import QtQuick
import QtQuick.Controls.Basic
import "qml/components"
ApplicationWindow {
    width:1200; height:780; visible:true
    MessageWorkspace { objectName:"workspace"; anchors.fill:parent; appBackend:testBackend }
}''', QUrl.fromLocalFile(str(ROOT / "object-message-test.qml")))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        workspace = window.findChild(QQuickItem, "workspace")
        QTest.qWait(100)
        def find(name):
            item = workspace.findChild(QObject, name)
            assert item is not None, name
            return item
        def click(name):
            item = find(name)
            point = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, pos=point)
            QTest.qWait(50)
        recipients = find("messageRecipientsPanel")
        preview = find("messagePreviewPanel")
        editor = find("messageTemplateInput")
        assert recipients.property("docked")
        assert recipients.width() == 228
        assert not preview.property("expanded")
        assert find("messageContentEditor").width() <= 760
        field = find("messageRecipientsInput")
        field.forceActiveFocus()
        window.setWidth(744)
        QTest.qWait(80)
        QTest.keyClick(window, Qt.Key_X)
        assert backend.message.recipientsText == "Alice\nBob", "Hidden recipient editor must not receive input"
        assert find("messageRecipientsToggleButton").hasActiveFocus()
        window.setWidth(1200)
        QTest.qWait(80)
        editor.setProperty("text", "Draft preserved {name}")
        click("messagePreviewToggleButton")
        assert preview.property("docked") and preview.width() == 336
        assert backend.message.templateText == "Draft preserved {name}"
        window.setWidth(744)
        QTest.qWait(100)
        assert not recipients.property("expanded")
        assert preview.property("floating") and preview.property("popupVisible")
        QTest.keyClick(window, Qt.Key_Escape)
        QTest.qWait(60)
        assert not preview.property("expanded")
        click("messageRecipientsToggleButton")
        assert recipients.property("popupVisible")
        field = find("messageRecipientsInput")
        assert field.property("text") == "Alice\nBob"
        field.setProperty("text", "Carol\nDave")
        click("messageRecipientsCloseButton")
        assert not recipients.property("expanded")
        window.setWidth(1200)
        QTest.qWait(80)
        assert not recipients.property("docked")
        assert find("messageTemplateInput") is editor
        assert backend.message.recipients() == ["Carol", "Dave"]
        assert not client.calls, "Preview and pane operations must never send a task"
        assert not warnings, warnings
        window.close()
        engine.deleteLater()
        app.processEvents()


def test_message_object_layout_and_persistent_panels():
    env = {**os.environ, "QT_QPA_PLATFORM":"offscreen", "QT_QUICK_BACKEND":"software", "PYTHONPATH":str(ROOT)}
    result = subprocess.run([sys.executable, __file__, "--exercise"], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__":
    exercise()
