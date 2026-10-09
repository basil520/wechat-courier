"""C monitor behavior with real controllers and the existing inert Agent fixture."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASES = ["step_flow", "step_flow_friend", "step_flow_preflight", "collapsed", "inspector", "blocked_recovery", "retry", "unknown",
         "cleanup", "restart", "notifications_message", "notifications_friend", "diagnostic_bounds"]


def exercise(case):
    from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt, QUrl
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest
    from app.friend_import import load_friend_records
    from tests.test_v3_controllers import make_backend

    app = QGuiApplication([])
    if os.name == "nt":
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyhbd.ttc")
        app.setFont(QFont("Microsoft YaHei UI"))
    clock = [100.0]
    with tempfile.TemporaryDirectory() as directory, patch(
        "app.controllers.time.monotonic", lambda: clock[0]
    ):
        if case == "step_flow_preflight":
            os.environ["WECHAT_COURIER_ACCEPTANCE"] = "1"
        backend, client = make_backend(Path(directory))
        backend.message.recipientsText = "Fixture Alice\nFixture Bob\nFixture Alice"
        backend.message.templateText = "Not sent: {name}"
        friend = case in {"notifications_friend", "step_flow_friend", "step_flow_preflight"}
        if friend:
            client.helloReceived.emit({"capabilities": {"friendSubmitEnabled": True}})
            backend.friends.model.replace_records(load_friend_records([
                ["\u59d3\u540d", "\u8d26\u53f7"], ["Fixture Alice", "fixture_01"],
                ["Fixture Bob", "fixture_02"],
            ]))
            backend.friends.model.setSelected(0, True)
            backend.friends.model.setSelected(1, True)
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        engine.rootContext().setContextProperty("testBackend", backend)
        engine.loadData(b'''import QtQuick
import QtQuick.Controls.Basic
import "qml/components"
import "qml/theme"
ApplicationWindow {
    width: 1104; height: 780; visible: true
    Binding { target: WxTheme; property: "isDark"; value: testBackend.settings.isDark }
    TaskMonitor {
        anchors.fill: parent
        taskBackend: testBackend.task; agentBackend: testBackend.agent
        taskKind: testBackend.task.kind === "friend_add" ? "friend_add" : "message_send"
    }
}''', QUrl.fromLocalFile(str(ROOT / "object-monitor-test.qml")))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        monitor = window.findChild(QQuickItem, "taskMonitor")
        assert monitor is not None
        QTest.qWait(80)

        def find(name):
            pending = [monitor]
            while pending:
                item = pending.pop()
                if item.objectName() == name:
                    return item
                pending.extend(item.childItems())
            item = monitor.findChild(QObject, name)
            assert item is not None, f"Missing monitor control: {name}"
            return item

        def click(name):
            item = find(name)
            assert item.isVisible() and item.isEnabled(), name
            point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
            QTest.mouseClick(window, Qt.LeftButton, pos=point.toPoint())
            QTest.qWait(50)

        def invoke(name):
            assert QMetaObject.invokeMethod(find(name), "clicked"), name
            QTest.qWait(30)

        def inside(name):
            item = find(name)
            assert item.isVisible(), f"{name} hidden by a folded ancestor"
            point = item.mapToScene(QPointF(0, 0))
            assert item.width() > 0 and item.height() > 0, name
            assert point.x() >= 0 and point.y() >= 0, name
            assert point.x() + item.width() <= window.width() + 1, name
            assert point.y() + item.height() <= window.height() + 1, name
            return item

        def start():
            assert (backend.task.startFriends() if friend else backend.task.startMessage())
            QTest.qWait(40)
            payload = next(c[2] for c in reversed(client.calls) if c[1] == "task.start")
            assert len(payload["items"]) == 2
            return payload

        def event(payload, **values):
            client.notificationReceived.emit("task.event", {
                "taskId": payload["taskId"], "itemId": payload["items"][0]["itemId"],
                "step": "target_selected", "outcome": "error", "errorCode": "TARGET_NOT_FOUND",
                "detail": "Inert fixture failure", "done": 1, "total": 2,
                "recoverable": True, "destructiveBoundaryCrossed": False,
                "wechatResponsive": True, **values,
            })
            QTest.qWait(30)

        def finish(payload, **values):
            client.notificationReceived.emit("task.finished", {
                "taskId": payload["taskId"], "outcome": "error", "done": 1, "total": 2,
                **values,
            })
            QTest.qWait(40)

        def outside_inspector(name):
            item = inside(name)
            ancestor = item.parentItem()
            while ancestor is not None:
                assert ancestor.objectName() != "taskStatusSidebar", name
                ancestor = ancestor.parentItem()

        def capture(name):
            target = Path(tempfile.gettempdir()) / "object-monitor-qml"
            target.mkdir(exist_ok=True)
            assert window.grabWindow().save(str(target / f"{name}.png"))

        try:
            if case.startswith("step_flow"):
                payload = start()
                assert inside("taskStageBar").isVisible()
                for i in range(4):
                    inside(f"taskStage-{i}")
                event(payload, step="add_friend_window_ready" if friend else "search_ready", outcome="success", errorCode="", done=0)
                assert not monitor.property("stepsExpanded")
                failure_step = "account_searched" if friend else "target_selected"
                failure_index = 3 if friend else 2
                event(payload, step=failure_step, outcome="unknown", recoverable=False)
                assert monitor.property("stepsExpanded"), "Unknown must reveal the timeline"
                steps = find("taskStepList")
                assert steps.property("columns") == 1
                first = find("taskStep-0").mapToScene(QPointF())
                second = find("taskStep-1").mapToScene(QPointF())
                assert first.x() == second.x() and second.y() > first.y()
                assert find("taskStep-0").property("completed") is False
                assert find("taskStep-1").property("completed") is True
                assert find(f"taskStep-{failure_index}").property("stepState") == "unknown"
                capture(f"{case}-unknown-wide")
                click("taskStepsToggleButton")
                event(payload, step=failure_step, outcome="unknown", recoverable=False)
                assert not monitor.property("stepsExpanded"), "Duplicate failure must not reopen"
                for width, height in [(744, 640), (1104, 780)]:
                    window.resize(width, height)
                    QTest.qWait(70)
                    inside("taskStageBar")
                    inside("taskPauseButton")
                    inside("taskStopButton")
                    capture(f"step-flow-{width}")
                finish(payload)
                payload = start()
                final_step = "preflight_completed" if case == "step_flow_preflight" else "submit_verified" if friend else "send_verified"
                final_index = 8 if case == "step_flow_friend" else 7
                event(payload, step=final_step, outcome="success", errorCode="")
                click("taskStepsToggleButton")
                assert find(f"taskStep-{final_index}").property("completed") is True
                node = find(f"taskStepNode-{final_index}")
                expression = QQmlExpression(QQmlEngine.contextForObject(node), node, "border.width")
                assert expression.evaluate()[0] == 0
                capture("step-flow-success")

            elif case == "collapsed":
                assert monitor.property("stepsExpanded") is False, "Inspector must default closed"
                assert monitor.property("logsExpanded") is False
                assert not find("taskStatusScroll").isVisible()
                assert not find("taskRuntimeLogList").isVisible()
                start()
                for width, height in [(1104, 780), (744, 600), (640, 373)]:
                    window.setWidth(width)
                    window.setHeight(height)
                    QTest.qWait(60)
                    queue = inside("taskQueueSurface")
                    assert queue.width() == pytest.approx(monitor.width(), abs=1)
                    assert queue.mapToScene(QPointF()).x() == 0
                    assert find("taskPageHeader").height() == 80
                    assert find("taskQueueHeader").height() == 40
                    assert find("taskQueueRow-0").height() == 40
                    inside("taskPauseButton")
                    inside("taskStopButton")
                    assert find("taskPauseButton").height() == 36
                    capture(f"collapsed-{width}")

            elif case == "inspector":
                payload = start()
                event(payload, step="composer_ready", outcome="working", done=0, errorCode="")
                queue = find("taskQueueSurface")
                original_height = queue.height()
                click("taskStepsToggleButton")
                assert monitor.property("stepsExpanded") is True
                scroll = inside("taskStatusScroll")
                assert scroll.height() <= 200
                assert queue.width() == monitor.width()
                assert queue.height() < original_height
                steps = find("taskStepList")
                assert steps.property("columns") == 1
                first = inside("taskStepNode-0").mapToScene(QPointF())
                second = inside("taskStepNode-1").mapToScene(QPointF())
                fifth = inside("taskStepNode-4").mapToScene(QPointF())
                assert second.y() > first.y() and second.x() == first.x()
                assert fifth.y() > first.y()
                assert find("taskStep-0").property("completed") is False
                assert find("taskStep-4").property("activeStep") is True
                event(payload, step="composer_ready")
                assert find("taskStep-4").property("failedStep") is True
                capture("expanded-wide")
                window.setWidth(640)
                window.setHeight(480)
                QTest.qWait(60)
                assert steps.property("columns") == 1
                assert scroll.height() <= 160
                assert scroll.property("contentHeight") > scroll.height()
                health = find("taskHealthSummary")
                assert health.mapToScene(QPointF()).y() > steps.mapToScene(QPointF()).y()
                inside("taskPauseButton")
                inside("taskStopButton")
                capture("expanded-narrow")
                click("taskLogToggleButton")
                assert find("taskRuntimeLogList").isVisible()
                inside("taskPauseButton")
                inside("taskStopButton")
                capture("both-drawers-narrow")
                click("taskLogToggleButton")
                click("taskStepsToggleButton")
                event(payload, step="composer_ready", outcome="working", done=0, errorCode="")
                window.setWidth(1104)
                window.setHeight(780)
                QTest.qWait(60)
                assert queue.height() == pytest.approx(original_height, abs=1)

            elif case == "blocked_recovery":
                payload = start()
                event(payload, errorCode="WINDOW_BLOCKED", recoverable=False)
                backend.agent.applyInspection({
                    "connected": True, "version": "4.1.13.65", "supported": True,
                    "processDetected": True, "windowResponsive": True, "windowEnabled": False,
                    "uiaReady": False, "reasonCode": "WINDOW_BLOCKED", "detail": "Inert blocker",
                })
                QTest.qWait(30)
                outside_inspector("taskDetectRecoveryButton")
                assert not find("taskDetectRecoveryButton").isEnabled()
                calls = len(client.calls)
                invoke("taskDetectRecoveryButton")
                assert len(client.calls) == calls, "Active cleanup and recovery must not overlap"
                finish(payload)
                for width, height in [(1104, 780), (744, 600), (640, 373)]:
                    window.setWidth(width)
                    window.setHeight(height)
                    QTest.qWait(60)
                    outside_inspector("taskDetectRecoveryButton")
                    outside_inspector("taskRecoveryHint")
                    inside("taskStopButton")
                calls = len([c for c in client.calls if c[1] == "wechat.inspect"])
                click("taskDetectRecoveryButton")
                assert len([c for c in client.calls if c[1] == "wechat.inspect"]) == calls + 1
                assert monitor.property("stepsExpanded") is True
                capture("blocked-recovery-narrow")

            elif case == "diagnostic_bounds":
                window.setWidth(744)
                window.setHeight(608)
                payload = start()
                event(payload, errorCode="RISK_CONTROL", riskKind="friend_frequency", recoverable=False)
                backend.agent.applyInspection({
                    "connected": True, "version": "4.1.13.65", "supported": True,
                    "processDetected": True, "windowResponsive": True, "windowEnabled": False,
                    "uiaReady": False, "reasonCode": "WINDOW_BLOCKED", "detail": "Inert blocker",
                })
                detail = "\n".join(f"Cleanup diagnostic line {i:02d}: <b>literal exception</b>"
                                   for i in range(1, 23))
                finish(payload, cleanup={"success": False, "reasonCode": "CLEANUP_FAILED", "detail": detail})
                assert backend.task.riskStopItemId
                assert backend.task.cleanupFailed and backend.task.recoveryHint
                assert monitor.property("stepsExpanded") is True
                assert monitor.property("logsExpanded") is False
                click("taskStepsToggleButton")
                capture("long-diagnostics-repro")
                outside_inspector("taskDetectRecoveryButton")
                inside("taskStepsToggleButton")
                inside("taskLogToggleButton")
                inside("taskFooter")
                inside("taskPauseButton")
                inside("taskStopButton")
                status = find("taskCleanupStatus")
                assert detail in status.property("text"), "Full error must not be discarded"
                plain = QQmlExpression(QQmlEngine.contextForObject(status), status, "textFormat === Text.PlainText")
                assert plain.evaluate() == (True, False), "Diagnostics must render untrusted text literally"
                viewport = inside("taskDiagnosticScroll")
                assert viewport.property("contentHeight") > viewport.height()
                assert viewport.height() <= 128
                bar = find("taskDiagnosticScrollBar")
                assert bar.isVisible()
                from PySide6.QtCore import QCoreApplication, QPoint
                from PySide6.QtGui import QWheelEvent
                point = viewport.mapToScene(QPointF(viewport.width() / 2, viewport.height() / 2))
                queue_y = find("taskQueueList").property("contentY")
                QCoreApplication.sendEvent(window, QWheelEvent(
                    point, QPointF(window.mapToGlobal(point.toPoint())), QPoint(), QPoint(0, -120),
                    Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
                ))
                QTest.qWait(60)
                assert viewport.property("contentItem").property("contentY") > 0, "Diagnostics must accept wheel scrolling"
                assert find("taskQueueList").property("contentY") == queue_y, "Diagnostics scroll independently of the queue"
                bar.setProperty("position", 1 - bar.property("size"))
                QTest.qWait(60)
                bottom = status.mapToScene(QPointF(0, status.height()))
                top = viewport.mapToScene(QPointF())
                assert top.y() <= bottom.y() <= top.y() + viewport.height(), "Last cleanup line must be readable"
                outside_inspector("taskRecoveryHint")
                capture("long-diagnostics-scrolled")
                for width, height in [(1104, 780), (744, 600), (640, 480), (640, 373)]:
                    window.setWidth(width)
                    window.setHeight(height)
                    QTest.qWait(60)
                    inside("taskDiagnosticScroll")
                    outside_inspector("taskDetectRecoveryButton")
                    inside("taskStepsToggleButton")
                    inside("taskLogToggleButton")
                    inside("taskFooter")
                    inside("taskPauseButton")
                    inside("taskStopButton")
                    assert monitor.property("stepsExpanded") is False
                    assert monitor.property("logsExpanded") is False
                calls = len([c for c in client.calls if c[1] == "wechat.inspect"])
                click("taskDetectRecoveryButton")
                assert len([c for c in client.calls if c[1] == "wechat.inspect"]) == calls + 1
                calls = len(client.calls)
                invoke("taskSafeRetryButton")
                assert len(client.calls) == calls, "Risk and cleanup failure must remain non-retryable"

            elif case in {"retry", "unknown", "cleanup"}:
                payload = start()
                event(payload, outcome="unknown" if case == "unknown" else "error")
                assert not find("taskSafeRetryButton").isVisible()
                calls = len(client.calls)
                invoke("taskSafeRetryButton")
                assert len(client.calls) == calls
                cleanup = {"success": False, "reasonCode": "CLEANUP_FAILED", "detail": "Fixture cleanup"}
                finish(payload, **({"cleanup": cleanup} if case == "cleanup" else {}))
                if case == "retry":
                    assert backend.task.safeRetryAvailable
                    outside_inspector("taskSafeRetryButton")
                    calls = len([c for c in client.calls if c[1] == "task.start"])
                    click("taskSafeRetryButton")
                    assert len([c for c in client.calls if c[1] == "task.start"]) == calls + 1
                    assert backend.task.active
                else:
                    if case == "cleanup":
                        outside_inspector("taskCleanupStatus")
                    assert not find("taskSafeRetryButton").isVisible()
                    calls = len(client.calls)
                    invoke("taskSafeRetryButton")
                    assert len(client.calls) == calls

            elif case == "restart":
                payload = start()
                event(payload, step="window_bound", errorCode="WECHAT_UNRESPONSIVE",
                      recoverable=False, wechatResponsive=False)
                finish(payload)
                assert backend.task.wechatRestartAvailable
                outside_inspector("taskRestartWechatButton")
                calls = len([c for c in client.calls if c[1] == "recovery.approve"])
                click("taskRestartWechatButton")
                assert len([c for c in client.calls if c[1] == "recovery.approve"]) == calls + 1
                assert not backend.task.wechatRestartAvailable
                invoke("taskRestartWechatButton")
                assert len([c for c in client.calls if c[1] == "recovery.approve"]) == calls + 1

            else:
                payload = start()
                assert monitor.property("stepsExpanded") is False
                clock[0] += 5
                backend.task.elapsedChanged.emit()
                QTest.qWait(30)
                assert "00:00:05" in find("taskElapsedTime").property("text")
                client.notificationReceived.emit("agent.status", {
                    "taskId": payload["taskId"], "status": "waiting", "remaining": 2.5,
                })
                QTest.qWait(30)
                assert "3 \u79d2" in find("taskIntervalCountdown").property("text")
                assert backend.task.intervalLabel in find("taskIntervalCountdown").property("text")
                click("taskPauseButton")
                assert backend.task.phase == "pausing"
                assert "\u5b89\u5168\u6682\u505c" in find("taskIntervalCountdown").property("text")
                clock[0] += 2
                client.notificationReceived.emit("agent.status", {
                    "taskId": payload["taskId"], "status": "paused",
                })
                clock[0] += 40
                backend.task.elapsedChanged.emit()
                QTest.qWait(30)
                assert "00:00:07" in find("taskElapsedTime").property("text")
                assert "\u5df2\u6682\u505c" in find("taskIntervalCountdown").property("text")
                click("taskPauseButton")
                assert backend.task.phase == "running"
                clock[0] += 3
                event(payload, step="submit_verified" if friend else "send_verified",
                      outcome="success", errorCode="", recoverable=False)
                assert "1 / 2" in find("taskProgressLabel").property("text")
                assert "\u6210\u529f 1" in find("taskResultCounts").property("text")
                click("taskStopButton")
                assert backend.task.phase == "stopping"
                clock[0] += 2
                finish(payload, outcome="stopped")
                clock[0] += 100
                backend.task.elapsedChanged.emit()
                QTest.qWait(30)
                assert "00:00:12" in find("taskElapsedTime").property("text")
                countdown = find("taskIntervalCountdown").property("text")
                assert "\u4efb\u52a1\u5df2\u7ed3\u675f" in countdown
                assert backend.task.intervalLabel in countdown
                assert backend.task._items._items[1].result == "stopped"
                assert not find("taskPauseButton").isEnabled()
                assert not find("taskStopButton").isEnabled()
                calls = len(client.calls)
                invoke("taskPauseButton")
                invoke("taskStopButton")
                assert len(client.calls) == calls

            assert not client.started, "Tests must never start Agent"
            assert not warnings, "\n".join(warnings)
        finally:
            backend.shutdown()
            window.close()
            engine.deleteLater()
            app.processEvents()


@pytest.mark.qml
@pytest.mark.parametrize("case", CASES)
def test_object_monitor_behavior(case):
    pytest.importorskip("PySide6.QtQuick")
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--exercise", case], cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT), "QT_QPA_PLATFORM": "offscreen",
             "QT_QUICK_BACKEND": "software", "WECHAT_COURIER_ACCEPTANCE": "0"},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__" and "--exercise" in sys.argv:
    exercise(sys.argv[-1])
