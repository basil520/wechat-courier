"""Formal C-object geometry gates, always in isolated offscreen Qt processes.

Run this file only while production QML is being migrated; it never creates a
real Agent, discovers local contacts, or drives task/business buttons.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "tests/manual_object_workspace_acceptance.py"
VISUAL = ROOT / ".artifacts/object-workspace/visual"


def _baseline_message_panels():
    """A test-first, real-main.qml probe, independent of the new runner."""
    sys.path.insert(0, str(ROOT))
    import tempfile
    from PySide6.QtCore import QObject, QUrl
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtTest import QTest
    from tests.test_v3_controllers import make_backend
    from app.window_shell import WindowShellController, configure_native_renderer

    app = QGuiApplication([])
    configure_native_renderer()
    app.setFont(QFont("Microsoft YaHei UI"))
    with tempfile.TemporaryDirectory() as directory:
        backend, client = make_backend(Path(directory))
        backend.contacts._discover = lambda *_: []
        shell = WindowShellController(native_supported=False)
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("backend", backend)
        engine.rootContext().setContextProperty("windowShell", shell)
        engine.load(QUrl.fromLocalFile(str(ROOT / "qml/main.qml")))
        assert engine.rootObjects(), "Formal main.qml did not load"
        window = engine.rootObjects()[0]
        try:
            QTest.qWait(1200)
            for size, expected in [((960, 680), 0), ((1320, 880), 228)]:
                window.resize(*size)
                QTest.qWait(100)
                panel = window.findChild(QObject, "messageRecipientsPanel")
                assert panel is not None, "C recipients panel has not been migrated"
                assert panel.property("width") == pytest.approx(expected, abs=1)
                preview = window.findChild(QObject, "messagePreviewPanel")
                assert preview is not None, "C preview panel has not been migrated"
                assert not preview.property("expanded"), "Preview must default closed"
                editor = window.findChild(QObject, "messageContentEditor")
                assert editor.property("width") <= 760
            assert not client.started and not client.calls
        finally:
            shell.detach()
            backend.shutdown()
            window.hide()
            engine.deleteLater()
            app.processEvents()


def test_formal_message_responsive_panels_test_first():
    pytest.importorskip("PySide6.QtQuick")
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--baseline"], cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT), "QT_QPA_PLATFORM": "offscreen",
             "QT_QUICK_BACKEND": "software", "QT_SCALE_FACTOR": "1",
             "QT_AUTO_SCREEN_SCALE_FACTOR": "0", "WECHAT_COURIER_ACCEPTANCE": "0"},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def runner():
    spec = importlib.util.spec_from_file_location("object_acceptance", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_default_matrix_covers_all_requested_axes(runner):
    cases = runner.build_cases()
    assert len(cases) == 36
    assert {tuple(c["size"]) for c in cases} == {(960, 680), (1320, 880), (1920, 1080)}
    assert {c["theme"] for c in cases} == {"light", "dark"}
    assert {c["sidebar"] for c in cases} == {216, 64}
    assert {c["scale"] for c in cases} == {1.0, 1.5, 2.0}
    assert len({runner.case_name(c) for c in cases}) == 36


def test_scale_env_is_explicit_and_does_not_mutate_parent(runner, monkeypatch):
    monkeypatch.setenv("QT_SCALE_FACTOR", "99")
    monkeypatch.setenv("QT_SCREEN_SCALE_FACTORS", "99")
    env = runner.child_environment(1.5, native=False)
    assert env["QT_SCALE_FACTOR"] == "1.5"
    assert env["QT_QPA_PLATFORM"] == "offscreen"
    assert env["QT_QUICK_BACKEND"] == "software"
    assert env["WECHAT_COURIER_ACCEPTANCE"] == "0"
    assert "QT_SCREEN_SCALE_FACTORS" not in env
    assert os.environ["QT_SCALE_FACTOR"] == "99"
    assert "NOT actual changed Windows DPI" in runner.SCALE_NOTICE


def test_native_env_leaves_renderer_choice_to_formal_shell(runner, monkeypatch):
    monkeypatch.setenv("QT_QUICK_BACKEND", "software")
    monkeypatch.setenv("QSG_RHI_BACKEND", "d3d11")
    env = runner.child_environment(1, native=True)
    assert env["QT_QPA_PLATFORM"] == "windows:darkmode=0"
    assert "QT_QUICK_BACKEND" not in env and "QSG_RHI_BACKEND" not in env


@pytest.mark.parametrize("widths,headers,rows", [
    ([44, 60, 112, 186, 126, 240, 180, 110], [0, 44, 104, 216, 402, 528, 768, 948],
     [0, 44, 104, 216, 402, 528, 768, 948]),
    ([130, 140, 140, 238, 185, 215], [0, 130, 270, 410, 648, 833],
     [0, 130, 270, 410, 648, 833]),
])
def test_geometry_validator_checks_every_column_edge(runner, widths, headers, rows):
    runner.assert_column_edges(widths, headers, rows)
    drifted = list(rows)
    drifted[-1] += 4
    with pytest.raises(AssertionError, match="column"):
        runner.assert_column_edges(widths, headers, drifted)
    with pytest.raises(AssertionError, match="column"):
        runner.assert_column_edges(widths, headers, rows[:-1])


def test_capture_order_is_desktop_first_for_native_only(runner):
    calls = []
    runner.capture_in_order(True, lambda: calls.append("desktop"), lambda: calls.append("client"))
    assert calls == ["desktop", "client"]
    calls.clear()
    runner.capture_in_order(False, lambda: calls.append("desktop"), lambda: calls.append("client"))
    assert calls == ["client"]
    with pytest.raises(RuntimeError):
        runner.capture_in_order(True, lambda: (_ for _ in ()).throw(RuntimeError("unfit")),
                                lambda: calls.append("forbidden-client"))
    assert "forbidden-client" not in calls


def test_output_is_confined_to_visual_artifacts(runner):
    assert runner.safe_output(VISUAL / "geometry-tests") == VISUAL / "geometry-tests"
    with pytest.raises(ValueError):
        runner.safe_output(ROOT / "qml")


def test_condition_wait_observes_deferred_geometry_without_mutating_it(runner):
    clock = [0.0]
    widths = iter([0, 0, 228])
    observed = [0]

    def pump(milliseconds):
        clock[0] += milliseconds / 1000
        observed[0] = next(widths)

    runner.wait_for_condition(lambda: observed[0] == 228, pump,
                              timeout=0.1, now=lambda: clock[0])
    assert observed[0] == 228 and clock[0] == pytest.approx(0.03)


def test_condition_wait_still_rejects_persistent_bad_geometry(runner):
    clock = [0.0]

    def pump(milliseconds):
        clock[0] += milliseconds / 1000

    with pytest.raises(AssertionError, match="Timed out"):
        runner.wait_for_condition(lambda: False, pump, timeout=0.03, now=lambda: clock[0])


@pytest.mark.parametrize("rectangle", [
    {"x": 216, "y": 992, "width": 48, "height": 138},
    {"x": 64, "y": 192, "width": 0, "height": 0},
    {"x": 1900, "y": 192, "width": 48, "height": 138},
])
def test_layout_settlement_rejects_zero_or_overflowing_rectangles(runner, rectangle):
    assert not runner.rectangle_fits(rectangle, 1920, 1080)
    assert runner.rectangle_fits({"x": 216, "y": 832, "width": 1704, "height": 200}, 1920, 1080)


@pytest.mark.qml
@pytest.mark.parametrize("scale", [1.0, 1.5, 2.0])
@pytest.mark.parametrize("sidebar", [216, 64])
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["960x680", "1320x880", "1920x1080"])
def test_formal_workspace_geometry(size, theme, sidebar, scale):
    pytest.importorskip("PySide6.QtQuick")
    output = VISUAL / "geometry-tests" / f"{size}-{theme}-{sidebar}-qt{scale:g}-{uuid4().hex[:8]}"
    result = subprocess.run(
        [sys.executable, str(RUNNER), "--sizes", size, "--themes", theme,
         "--sidebars", str(sidebar), "--scales", str(scale), "--check-only",
         "--output", str(output)], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90,
    )
    report_path = output / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    assert result.returncode == 0, result.stdout + result.stderr + json.dumps(report, indent=2)
    assert report["status"] == "passed"
    case = report["cases"][0]
    assert case["safety"]["agentCalls"] == []
    assert case["safety"]["contactsReaderStarts"] == 0
    assert case["safety"]["agentStarted"] is False
    assert case["statePreserved"] is True
    assert case["dpi"]["devicePixelRatio"] == pytest.approx(scale)
    assert {scene["name"] for scene in case["scenes"]} == {
        "message", "friend", "contact", "message-monitor", "friend-monitor", "settings"}


if __name__ == "__main__" and "--baseline" in sys.argv:
    _baseline_message_panels()
