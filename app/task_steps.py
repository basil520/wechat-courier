"""Read-only UI projection of existing task and action notifications."""


MESSAGE_CODES = (
    "window_bound", "search_ready", "target_selected", "target_verified",
    "composer_ready", "content_inserted", "send_triggered", "send_verified",
)
FRIEND_CODES = (
    "window_bound", "add_friend_window_ready", "account_inserted", "account_searched",
    "profile_verified", "request_form_ready", "fields_verified", "submit_triggered", "submit_verified",
)
TERMINAL_CODES = {"send_verified", "submit_verified", "preflight_completed"}


class StepPresentation:
    def __init__(self):
        self.reset("", "", [])

    def reset(self, kind, task_id, items, *, preflight=False):
        self._task_id = task_id
        self._codes = MESSAGE_CODES if kind == "message_send" else (
            FRIEND_CODES[:7] + ("preflight_completed",) if preflight else FRIEND_CODES
        )
        self._items = {
            str(item["itemId"]): (index, str(item.get("target") or item.get("account", "")))
            for index, item in enumerate(items)
        }
        self._order = -1
        self._item_id = self._target = self._step = self._detail = self._error = ""
        self._states = dict.fromkeys(self._codes, "pending")
        self._terminal = self._closed = False
        self._action_id = ""

    def snapshot(self):
        return {"taskId": self._task_id, "itemId": self._item_id, "target": self._target,
                "stepCode": self._step, "states": dict(self._states),
                "detail": self._detail, "errorCode": self._error}

    def apply(self, method, params):
        if self._closed or params.get("taskId") != self._task_id:
            return False
        item_id, step = str(params.get("itemId", "")), str(params.get("step", ""))
        if item_id not in self._items or step not in self._codes:
            return False
        is_event = method == "task.event"
        status = params.get("status", "")
        if not is_event and (method != "agent.status" or params.get("action") in {"finish_task", "inspect"}
                             or status not in {"uia_action_started", "uia_action_progress", "uia_action_completed"}):
            return False
        order, target = self._items[item_id]
        if order < self._order or (order == self._order and self._terminal):
            return False
        before = self.snapshot()
        if order > self._order:
            self._order, self._item_id, self._target = order, item_id, target
            self._states = dict.fromkeys(self._codes, "pending")
            self._terminal = False
            self._step = self._detail = self._error = self._action_id = ""
        if is_event:
            outcome = str(params.get("outcome", "working"))
            if outcome not in {"pending", "working", "success", "error", "unknown", "stopped"}:
                return False
            self._step = step
            self._states[step] = outcome
            self._detail = str(params.get("detail", ""))
            self._error = str(params.get("errorCode", ""))
            self._terminal = outcome in {"error", "unknown", "stopped"} or (
                outcome == "success" and step in TERMINAL_CODES)
        elif status == "uia_action_started":
            # An earlier action means preparation is being repeated, not completed.
            if self._step and self._codes.index(step) < self._codes.index(self._step):
                for code in self._codes[self._codes.index(step):]:
                    self._states[code] = "pending"
            elif self._step != step and self._states.get(self._step) == "working":
                self._states[self._step] = "visited"
            self._step = step
            self._states[step] = "working"
            self._action_id = str(params.get("actionId", ""))
            self._detail = self._error = ""
        elif step == self._step and str(params.get("actionId", "")) == self._action_id:
            if status == "uia_action_completed" and self._states[step] == "working":
                # Completed is emitted from finally, including when the action raises.
                self._states[step] = "visited"
            elif status == "uia_action_progress":
                self._detail = str(params.get("detail", ""))
        return before != self.snapshot()

    def finish(self, outcome):
        before = self.snapshot()
        self._closed = True
        for code, state in self._states.items():
            if state == "working":
                self._states[code] = "stopped" if outcome == "stopped" else "visited"
        return before != self.snapshot()
