from tests.test_v3_controllers import make_backend


def presentation():
    from app.task_steps import StepPresentation

    view = StepPresentation()
    view.reset("message_send", "task", [
        {"itemId": "first", "target": "Fixture Alice"},
        {"itemId": "second", "target": "Fixture Bob"},
    ])
    return view


def action(view, step, status="uia_action_started", **extra):
    return view.apply("agent.status", {
        "taskId": "task", "itemId": "first", "step": step,
        "status": status, "action": "fixture_action", "actionId": step, **extra,
    })


def event(view, step, outcome, **extra):
    return view.apply("task.event", {
        "taskId": "task", "itemId": "first", "step": step,
        "outcome": outcome, **extra,
    })


def test_action_completion_does_not_claim_success_or_infer_previous_success():
    view = presentation()
    action(view, "window_bound")
    action(view, "window_bound", "uia_action_completed")
    assert view.snapshot()["states"]["window_bound"] == "visited"
    action(view, "target_selected")
    assert view.snapshot()["states"]["search_ready"] == "pending"
    event(view, "target_selected", "error", errorCode="TARGET_NOT_FOUND")
    assert view.snapshot()["states"]["target_selected"] == "error"
    assert view.snapshot()["states"]["window_bound"] != "success"


def test_explicit_success_and_unknown_are_preserved_during_cleanup():
    view = presentation()
    event(view, "send_triggered", "success")
    event(view, "send_verified", "unknown", detail="Unconfirmed fixture")
    before = view.snapshot()
    assert not action(view, "window_bound", action="finish_task")
    assert not action(view, "send_verified", "uia_action_completed")
    view.finish("error")
    assert view.snapshot()["states"]["send_triggered"] == "success"
    assert view.snapshot()["states"]["send_verified"] == "unknown"
    assert view.snapshot()["detail"] == before["detail"]


def test_new_item_resets_steps_and_rejects_old_item_and_old_task():
    view = presentation()
    event(view, "send_verified", "success")
    action(view, "window_bound", itemId="second")
    state = view.snapshot()
    assert state["target"] == "Fixture Bob"
    assert state["states"]["send_verified"] == "pending"
    assert not event(view, "send_verified", "error")
    assert not action(view, "target_selected", taskId="old", itemId="second")
    assert view.snapshot() == state


def test_retry_rewinds_display_and_stop_does_not_mark_steps_successful():
    view = presentation()
    event(view, "window_bound", "success")
    action(view, "content_inserted")
    action(view, "window_bound")
    assert view.snapshot()["states"]["content_inserted"] == "pending"
    assert view.snapshot()["states"]["window_bound"] == "working"
    view.finish("stopped")
    assert view.snapshot()["states"]["window_bound"] == "stopped"


def test_controller_projection_is_readonly_and_does_not_change_business_result(tmp_path, qapp):
    backend, client = make_backend(tmp_path)
    try:
        backend.message.recipientsText = "Fixture Alice"
        backend.message.templateText = "Fixture only"
        assert backend.task.startMessage()
        payload = client.calls[-1][2]
        before = backend.task.currentOutcome
        calls = len(client.calls)
        client.notificationReceived.emit("agent.status", {
            "taskId": payload["taskId"], "itemId": payload["items"][0]["itemId"],
            "status": "uia_action_started", "step": "target_selected", "action": "search_contacts",
        })
        state = backend.task.stepPresentation
        assert state["target"] == "Fixture Alice"
        assert state["states"]["target_selected"] == "working"
        assert backend.task.currentOutcome == before
        assert len(client.calls) == calls
        state["states"]["target_selected"] = "success"
        assert backend.task.stepPresentation["states"]["target_selected"] == "working"
        backend.task.pause()
        client.notificationReceived.emit("agent.status", {"taskId": payload["taskId"], "status": "paused"})
        before_pause = backend.task.stepPresentation
        client.notificationReceived.emit("agent.status", {
            "taskId": payload["taskId"], "itemId": payload["items"][0]["itemId"],
            "status": "uia_action_started", "step": "content_inserted", "action": "insert_content",
        })
        assert backend.task.stepPresentation == before_pause
    finally:
        backend.shutdown()
