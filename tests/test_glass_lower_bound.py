"""The stored glass value is an alpha parameter, never whole-window opacity."""
from app.backend import BackendController
from app.win32_helper import _opacity_to_alpha

import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def test_glass_accepts_five_without_quantizing_existing_values():
    assert BackendController._clamp_glass_opacity(5) == 5
    assert BackendController._clamp_glass_opacity(-10) == 5
    assert BackendController._clamp_glass_opacity(83) == 83
    assert BackendController._clamp_glass_opacity(95) == 90
    assert BackendController._clamp_glass_opacity("broken") == 72


def test_native_tint_accepts_five_percent():
    assert _opacity_to_alpha(5) == 13
    assert _opacity_to_alpha(0) == 13
    assert _opacity_to_alpha(72) == 184


def exercise_settings():
    from PySide6.QtCore import QObject, QMetaObject, QUrl, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest
    from tests.test_v3_controllers import make_backend

    app = QGuiApplication([])
    with tempfile.TemporaryDirectory() as directory:
        backend, client = make_backend(Path(directory))
        assert backend.settings.glassOpacity == 72
        backend.settings.glassOpacity = 83
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        engine.rootContext().setContextProperty("testBackend", backend)
        engine.loadData(b'''import QtQuick
import QtQuick.Controls.Basic
import "qml/components"
import "qml/theme"
ApplicationWindow {
    width:960; height:680; visible:true
    Component.onCompleted: {
        WxTheme.glassEnabled = testBackend.settings.glassEnabled
        WxTheme.glassOpacity = testBackend.settings.glassOpacity
    }
    SettingsDialog { objectName:"dialog"; appBackend:testBackend; sectionIndex:3 }
}''', QUrl.fromLocalFile(str(ROOT / "glass-settings-test.qml")))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        dialog = window.findChild(QObject, "dialog")
        assert QMetaObject.invokeMethod(dialog, "open")
        QTest.qWait(120)
        slider = dialog.findChild(QQuickItem, "settingsGlassOpacitySlider")
        assert slider is not None
        assert (slider.property("from"), slider.property("to"), slider.property("stepSize")) == (5, 90, 5)
        assert slider.property("value") == 83, "Opening settings must not snap stored values"
        slider.forceActiveFocus()
        for _ in range(18):
            QTest.keyClick(window, Qt.Key_Left)
        QTest.qWait(40)
        assert backend.settings.glassOpacity == 5
        assert slider.property("value") == 5
        for value in (45, 72, 90):
            slider.setProperty("value", value)
            assert QMetaObject.invokeMethod(slider, "moved")
            QTest.qWait(20)
            assert backend.settings.glassOpacity == value
        slider.setProperty("value", 5)
        assert QMetaObject.invokeMethod(slider, "moved")
        assert QMetaObject.invokeMethod(dialog, "close")
        reopened, _ = make_backend(Path(directory))
        assert reopened.settings.glassOpacity == 5
        assert not client.calls
        assert not warnings, warnings
        reopened.shutdown()
        backend.shutdown()
        window.close()
        engine.deleteLater()
        app.processEvents()


def test_real_settings_slider_preserves_and_persists_glass_values():
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "PYTHONPATH": str(ROOT)}
    result = subprocess.run([sys.executable, __file__, "--exercise"], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=35)
    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__":
    exercise_settings()
