import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "../theme"

Item {
    id: root
    objectName: "taskMonitor"
    property var taskBackend: null
    property var agentBackend: null
    property string taskKind: "message_send"
    property bool logsExpanded: false
    property bool stepsExpanded: false
    property string displayedTaskId: ""
    property string revealedAnomaly: ""
    readonly property var presentation: taskBackend && taskBackend.stepPresentation !== undefined ? taskBackend.stepPresentation : ({})
    readonly property string displayStepCode: presentation.itemId ? presentation.stepCode : taskBackend ? taskBackend.currentStepCode : ""
    readonly property string displayTarget: presentation.target || ""
    readonly property string displayState: stateFor(displayStepCode)
    readonly property var stages: taskKind === "message_send"
        ? [["准备", 0, 1], ["定位", 2, 3], ["编写", 4, 5], ["发送", 6, 7]]
        : [["准备", 0, 1], ["查找", 2, 3], ["核对", 4, 6], [friendPreflightMode ? "预检" : "提交", 7, steps.length - 1]]
    signal requestEdit()
    readonly property bool friendPreflightMode: taskKind === "friend_add"
        && taskBackend && taskBackend.acceptanceEnabled
    readonly property bool canSafeRetry: !!(taskBackend && taskBackend.safeRetryAvailable
        && !taskBackend.active && !taskBackend.cleanupFailed && taskBackend.currentOutcome !== "unknown")
    readonly property bool canDetectRecovery: !!(taskBackend && agentBackend
        && !agentBackend.automationReady && !taskBackend.taskWindowReady && !taskBackend.active)
    readonly property bool showDetectRecovery: !!(taskBackend && agentBackend
        && !agentBackend.automationReady && !taskBackend.taskWindowReady)
    readonly property bool showRestartWechat: !!(taskBackend && taskBackend.wechatRestartAvailable)
    readonly property bool showRecovery: showDetectRecovery || canSafeRetry || showRestartWechat
        || !!(taskBackend && taskBackend.recoveryHint.length > 0)
    // Diagnostic text has its own viewport; long errors cannot consume action space.
    readonly property real diagnosticBudget: Math.max(0, height - pageHeader.height - summary.height
        - (recoverySurface.visible ? recoverySurface.height : 0) - taskFooter.height - stageBar.height
        - (height < 500 ? 0 : 40))
    // Share spare height between drawers without displacing safety actions or the footer.
    readonly property real drawerBudget: Math.max(0, height - pageHeader.height - summary.height
        - (diagnosticScroll.visible ? diagnosticScroll.height : 0)
        - (recoverySurface.visible ? recoverySurface.height : 0) - taskFooter.height - stageBar.height - 70)
    readonly property var messageSteps: [
        ["window_bound", "绑定微信窗口"], ["search_ready", "准备搜索入口"],
        ["target_selected", "选择目标"], ["target_verified", "核对目标"],
        ["composer_ready", "准备输入框"], ["content_inserted", "写入内容"],
        ["send_triggered", "触发发送"], ["send_verified", "确认发送结果"]
    ]
    readonly property var friendSteps: friendPreflightMode ? [
        ["window_bound", "绑定微信窗口"], ["add_friend_window_ready", "准备添加好友窗口"],
        ["account_inserted", "写入账号"], ["account_searched", "搜索账号"],
        ["profile_verified", "核对资料"], ["request_form_ready", "准备申请窗口"],
        ["fields_verified", "核对申请内容"], ["preflight_completed", "完成表单预检"]
    ] : [
        ["window_bound", "绑定微信窗口"], ["add_friend_window_ready", "准备添加好友窗口"],
        ["account_inserted", "写入账号"], ["account_searched", "搜索账号"],
        ["profile_verified", "核对资料"], ["request_form_ready", "准备申请窗口"],
        ["fields_verified", "核对申请内容"], ["submit_triggered", "点击确定"],
        ["submit_verified", "确认提交结果"]
    ]
    readonly property var steps: taskKind === "message_send" ? messageSteps : friendSteps

    function stepIndex(code) {
        for (var i = 0; i < steps.length; ++i) {
            if (steps[i][0] === code) return i
        }
        return -1
    }

    function stateFor(code) {
        if (presentation.itemId && presentation.states) return presentation.states[code] || "pending"
        return taskBackend && code === taskBackend.currentStepCode ? taskBackend.currentOutcome : "pending"
    }
    function stateLabel(state) {
        return state === "success" ? "已完成" : state === "error" ? "失败"
            : state === "unknown" ? "结果未知" : state === "visited" ? "待确认"
            : state === "stopped" ? "已停止" : state === "working"
                ? (taskBackend && taskBackend.phase === "paused" ? "已暂停" : "进行中") : "未开始"
    }
    function stateColor(state) {
        return state === "success" ? WxTheme.clSuccessText : state === "error" ? WxTheme.clDangerNew
            : state === "unknown" || state === "visited" ? WxTheme.clWarningText
            : state === "working" ? WxTheme.clPrimary : WxTheme.clTextHint
    }
    function stageState(stage) {
        var complete = true
        var priority = ["error", "unknown", "working", "stopped", "visited"]
        for (var p = 0; p < priority.length; ++p)
            for (var i = stage[1]; i <= stage[2]; ++i)
                if (stateFor(steps[i][0]) === priority[p]) return priority[p]
        for (var j = stage[1]; j <= stage[2]; ++j)
            complete = complete && stateFor(steps[j][0]) === "success"
        return complete ? "success" : "pending"
    }
    function syncPresentation() {
        var taskId = presentation.taskId || ""
        if (taskId !== displayedTaskId) {
            displayedTaskId = taskId
            revealedAnomaly = ""
            stepsExpanded = false
        }
        if (displayState !== "error" && displayState !== "unknown") return
        var token = taskId + "/" + (presentation.itemId || "") + "/" + displayStepCode + "/" + (presentation.errorCode || "")
        if (token === revealedAnomaly) return
        revealedAnomaly = token
        stepsExpanded = true
        Qt.callLater(function() {
            var item = detailSteps.itemAt(root.stepIndex(root.displayStepCode))
            if (item && statusScroll.contentItem)
                statusScroll.contentItem.contentY = Math.max(0, Math.min(item.y,
                    statusScroll.contentHeight - statusScroll.availableHeight))
        })
    }

    function locateRiskStop() {
        if (!root.taskBackend || !root.taskBackend.riskStopItemId) return
        var items = root.taskBackend.items
        if (!items || typeof items.indexOfItem !== "function") return
        var row = items.indexOfItem(root.taskBackend.riskStopItemId)
        if (row >= 0) Qt.callLater(function() {
            queueList.currentIndex = row
            queueList.positionViewAtIndex(row, ListView.Contain)
        })
    }

    Connections {
        target: root.taskBackend
        ignoreUnknownSignals: true
        function onExecutionStateChanged() { root.locateRiskStop(); root.syncPresentation() }
        function onStepPresentationChanged() { root.syncPresentation() }
        function onCurrentStepChanged() { root.syncPresentation() }
    }
    Component.onCompleted: { locateRiskStop(); syncPresentation() }

    Rectangle { anchors.fill: parent; color: WxTheme.clBgPrimary }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        Rectangle {
            id: pageHeader
            Layout.fillWidth: true
            objectName: "taskPageHeader"
            Layout.preferredHeight: 80
            color: WxTheme.clBgPrimary
            WorkspaceHeader {
                anchors.fill: parent
                eyebrow: root.taskKind === "message_send" ? "任务 / 消息" : "任务 / 好友"
                title: root.taskKind === "message_send" ? "消息发送队列"
                    : root.friendPreflightMode ? "好友表单预检队列" : "好友申请队列"
                titleObjectName: "taskPageTitle"
                WxButton {
                    objectName: "taskReturnToEditorButton"
                    Accessible.name: root.taskBackend && root.taskBackend.acceptanceEnabled ? "taskReturnToEditorButton" : text
                    text: "返回编辑"; iconName: "undo"
                    visible: !!(root.taskBackend && !root.taskBackend.active)
                    onClicked: if (root.taskBackend && !root.taskBackend.active) root.requestEdit()
                }
            }
            Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: WxTheme.clSurfaceBorder }
        }
        Rectangle {
            id: summary
            objectName: "taskSummary"
            Layout.fillWidth: true; Layout.preferredHeight: root.height < 600 ? 72 : 96
            color: WxTheme.clBgPrimary
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 24; anchors.rightMargin: 24
                anchors.topMargin: 8; anchors.bottomMargin: 8
                spacing: root.width >= 900 ? 24 : 16
                ColumnLayout {
                    objectName: "taskElapsedTime"
                    readonly property string text: "累计耗时 " + elapsedValue.text
                    Accessible.role: Accessible.StaticText; Accessible.name: text
                    Layout.preferredWidth: 104; Layout.maximumWidth: 104; Layout.fillWidth: false
                    spacing: 4
                    Text {
                        text: "累计耗时"; textFormat: Text.PlainText
                        color: WxTheme.clTextSecondary
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                    }
                    Text {
                        id: elapsedValue
                        text: root.taskBackend && root.taskBackend.elapsedLabel ? root.taskBackend.elapsedLabel : "00:00:00"
                        textFormat: Text.PlainText
                        color: WxTheme.clTextPrimary
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeTitle; font.bold: true
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 100
                    spacing: 6
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            objectName: "taskProgressLabel"
                            Accessible.role: Accessible.StaticText; Accessible.name: "处理进度 · " + text
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: "已处理 " + (root.taskBackend ? root.taskBackend.done + " / " + root.taskBackend.total : "0 / 0")
                            textFormat: Text.PlainText
                            color: WxTheme.clTextSecondary
                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                            elide: Text.ElideRight
                        }
                        Text {
                            objectName: "taskProgressPercent"
                            text: root.taskBackend ? Math.round(root.taskBackend.progress * 100) + "%" : "0%"
                            textFormat: Text.PlainText
                            color: WxTheme.clTextSecondary
                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                        }
                    }
                    Rectangle {
                        objectName: "taskProgressTrack"
                        Layout.fillWidth: true; Layout.preferredHeight: 4
                        color: WxTheme.clProgressTrack
                        Rectangle {
                            width: parent.width * Math.max(0, Math.min(1, root.taskBackend ? root.taskBackend.progress : 0))
                            height: parent.height; color: WxTheme.clPrimary
                            Behavior on width { NumberAnimation { duration: WxTheme.animProgress } }
                        }
                    }
                    Text {
                        objectName: "taskResultCounts"
                        Accessible.role: Accessible.StaticText; Accessible.name: text
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        text: root.taskBackend ? "成功 " + root.taskBackend.successCount
                            + " · 失败 " + root.taskBackend.failureCount + " · 未知 " + root.taskBackend.unknownCount
                            + (root.taskBackend.active ? " · 剩余 " : " · 未执行 ")
                            + Math.max(0, root.taskBackend.total - root.taskBackend.done) : "等待任务"
                        textFormat: Text.PlainText
                        color: WxTheme.clTextSecondary
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                        elide: Text.ElideRight
                    }
                }
                ColumnLayout {
                    Layout.preferredWidth: Math.min(240, root.width * 0.3); Layout.minimumWidth: 0
                    Layout.maximumWidth: Layout.preferredWidth; Layout.fillWidth: false
                    spacing: 6
                    Text {
                        objectName: "taskSummaryPhase"
                        Layout.fillWidth: true
                        text: !root.taskBackend || !root.taskBackend.active ? (root.taskBackend && root.taskBackend.phase === "error" ? "任务失败" : "任务已结束")
                            : root.taskBackend.phase === "paused" ? "已暂停" : root.taskBackend.phase === "pausing" ? "正在安全暂停"
                            : root.taskBackend.phase === "stopping" ? "正在安全停止" : "任务执行中"
                        textFormat: Text.PlainText; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight
                        color: WxTheme.clTextPrimary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                    }
                    Text {
                        objectName: "taskIntervalCountdown"
                        Accessible.role: Accessible.StaticText; Accessible.name: text
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        text: root.taskBackend && root.taskBackend.active
                            ? (root.taskBackend.phase === "paused" ? "已暂停"
                                : root.taskBackend.phase === "pausing" ? "正在安全暂停"
                                : root.taskBackend.phase === "stopping" ? "正在安全停止"
                                : root.taskBackend.waitingRemaining > 0
                                    ? "下一条将在 " + Math.ceil(root.taskBackend.waitingRemaining) + " 秒后开始" : "正在处理当前项目")
                                + (root.taskBackend.intervalLabel ? " · " + root.taskBackend.intervalLabel : "")
                            : "任务已结束" + (root.taskBackend && root.taskBackend.intervalLabel ? " · " + root.taskBackend.intervalLabel : "")
                        textFormat: Text.PlainText
                        color: root.taskBackend && root.taskBackend.active ? WxTheme.clTextPrimary : WxTheme.clTextSecondary
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall; font.bold: true
                        wrapMode: Text.Wrap; horizontalAlignment: Text.AlignRight
                    }
                }
            }
        }
        ScrollView {
            id: diagnosticScroll
            objectName: "taskDiagnosticScroll"
            Accessible.name: "任务诊断"
            visible: !!(root.taskBackend && (root.taskBackend.riskStopItemId
                || Object.keys(root.taskBackend.cleanupResult).length > 0 || root.taskBackend.recoveryHint.length > 0))
            Layout.fillWidth: true; Layout.minimumHeight: 0
            Layout.preferredHeight: visible ? Math.min(diagnosticContent.implicitHeight,
                root.height < 600 ? 96 : 128, root.diagnosticBudget) : 0
            Layout.maximumHeight: Layout.preferredHeight
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal: WxScrollBar { policy: ScrollBar.AlwaysOff }
            ScrollBar.vertical: WxScrollBar {
                objectName: "taskDiagnosticScrollBar"
                visible: diagnosticScroll.contentHeight > diagnosticScroll.availableHeight
                policy: ScrollBar.AsNeeded
            }
            ColumnLayout {
                id: diagnosticContent
                width: diagnosticScroll.availableWidth; spacing: 0
                Rectangle {
                    visible: !!(root.taskBackend && root.taskBackend.riskStopItemId)
                    Layout.fillWidth: true; Layout.preferredHeight: visible ? riskStopText.implicitHeight + 12 : 0
                    color: WxTheme.clDangerSoft
                    Text {
                        id: riskStopText
                        objectName: "taskRiskStopLocation"
                        Accessible.role: Accessible.StaticText; Accessible.name: text
                        anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 16; anchors.verticalCenter: parent.verticalCenter
                        text: root.taskBackend && root.taskBackend.riskStopLabel ? root.taskBackend.riskStopLabel : ""
                        textFormat: Text.PlainText; wrapMode: Text.Wrap
                        color: WxTheme.clDangerNew
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall; font.bold: true
                    }
                }
                Rectangle {
                    visible: !!(root.taskBackend && Object.keys(root.taskBackend.cleanupResult).length > 0)
                    Layout.fillWidth: true; Layout.preferredHeight: visible ? cleanupText.implicitHeight + 12 : 0
                    color: root.taskBackend && root.taskBackend.cleanupFailed ? WxTheme.clWarningSoft : WxTheme.clBgSecondary
                    Text {
                        id: cleanupText
                        objectName: "taskCleanupStatus"
                        Accessible.role: Accessible.StaticText; Accessible.name: text
                        anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 16; anchors.verticalCenter: parent.verticalCenter
                        text: root.taskBackend ? (root.taskBackend.cleanupFailed ? "任务清理失败" : "任务清理完成")
                            + (root.taskBackend.cleanupResult.reasonCode ? " · " + root.taskBackend.cleanupResult.reasonCode : "")
                            + (root.taskBackend.cleanupResult.detail ? "：" + root.taskBackend.cleanupResult.detail : "") : ""
                        textFormat: Text.PlainText; wrapMode: Text.Wrap
                        color: root.taskBackend && root.taskBackend.cleanupFailed ? WxTheme.clWarningText : WxTheme.clTextSecondary
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                    }
                }
                Rectangle {
                    visible: !!(root.taskBackend && root.taskBackend.recoveryHint.length > 0)
                    Layout.fillWidth: true; Layout.preferredHeight: visible ? recoveryHintText.implicitHeight + 16 : 0
                    color: WxTheme.clWarningSoft
                    Text {
                        id: recoveryHintText
                        objectName: "taskRecoveryHint"
                        Accessible.role: Accessible.StaticText; Accessible.name: text
                        anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 24; anchors.verticalCenter: parent.verticalCenter
                        text: root.taskBackend ? root.taskBackend.recoveryHint : ""
                        textFormat: Text.PlainText; wrapMode: Text.Wrap; color: WxTheme.clWarningText
                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                    }
                }
            }
        }
        Rectangle {
            id: recoverySurface
            objectName: "taskRecoverySurface"
            visible: root.canSafeRetry || root.showDetectRecovery || root.showRestartWechat
            Layout.fillWidth: true; Layout.preferredHeight: visible ? recoveryActions.implicitHeight + 16 : 0
            color: WxTheme.clWarningSoft
            Flow {
                id: recoveryActions
                anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 24; anchors.rightMargin: 24
                spacing: 8
                WxButton {
                    objectName: "taskSafeRetryButton"
                    Accessible.name: text
                    visible: root.canSafeRetry; enabled: root.canSafeRetry; text: "安全重试本条"
                    iconName: "refresh"
                    onClicked: if (root.canSafeRetry) root.taskBackend.retryFailedItem()
                }
                WxButton {
                    objectName: "taskDetectRecoveryButton"
                    Accessible.name: text
                    visible: root.showDetectRecovery
                    text: "检测微信恢复"; iconName: "search"; enabled: root.canDetectRecovery
                    onClicked: if (root.canDetectRecovery) root.taskBackend.detectWechatRecovery()
                }
                WxButton {
                    objectName: "taskRestartWechatButton"
                    Accessible.name: text
                    visible: root.showRestartWechat
                    enabled: !!(root.taskBackend && !root.taskBackend.active && root.taskBackend.wechatRestartAvailable)
                    text: "重启微信"; iconName: "refresh"
                    onClicked: if (enabled && root.taskBackend && !root.taskBackend.active && root.taskBackend.wechatRestartAvailable) root.taskBackend.restartWechatAfterFailure()
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
            spacing: 0
            Rectangle {
                objectName: "taskQueueSurface"
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0; Layout.minimumHeight: 0
                color: WxTheme.clBgPrimary
                ColumnLayout {
                    anchors.fill: parent; spacing: 0
                    // A common horizontal viewport keeps header and virtualized rows aligned.
                    Flickable {
                        id: queueScroll
                        objectName: "taskQueueScroll"
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                        contentWidth: Math.max(width, 660); contentHeight: height
                        flickableDirection: Flickable.HorizontalFlick
                        boundsBehavior: Flickable.StopAtBounds; clip: true
                        ScrollBar.horizontal: WxScrollBar {
                            id: queueHorizontalBar
                            objectName: "taskQueueHorizontalScrollBar"
                            visible: queueScroll.contentWidth > queueScroll.width
                            policy: ScrollBar.AsNeeded
                        }
                        ColumnLayout {
                            width: queueScroll.contentWidth
                            height: queueScroll.height - (queueHorizontalBar.visible ? 10 : 0)
                            spacing: 0
                            Rectangle {
                                objectName: "taskQueueHeader"
                                Layout.fillWidth: true; Layout.preferredHeight: 40
                                color: WxTheme.clBgSecondary; border.color: WxTheme.clSurfaceBorder
                                RowLayout {
                                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 8
                                    Text { text: "原序号"; textFormat: Text.PlainText; Layout.preferredWidth: 54; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text { text: taskKind === "message_send" ? "好友" : "账号"; textFormat: Text.PlainText; Layout.preferredWidth: 164; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text { text: "当前状态"; textFormat: Text.PlainText; Layout.fillWidth: true; Layout.minimumWidth: 0; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text { objectName: "taskQueueResultHeader"; text: "结果"; textFormat: Text.PlainText; Layout.preferredWidth: 82; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text { text: "耗时"; textFormat: Text.PlainText; Layout.preferredWidth: 64; horizontalAlignment: Text.AlignRight; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                }
                            }
                            ListView {
                                id: queueList
                                objectName: "taskQueueList"
                                Accessible.name: "任务队列"
                                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                                model: root.taskBackend ? root.taskBackend.items : null
                                clip: true; boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: WxScrollBar {
                                    objectName: "taskQueueVerticalScrollBar"
                                    parent: queueScroll
                                    x: queueScroll.width - width
                                    y: 40
                                    height: queueList.height
                                    z: 2
                                    visible: queueList.contentHeight > queueList.height
                                    policy: ScrollBar.AsNeeded
                                }
                                delegate: Rectangle {
                                    id: queueRow
                                    required property int index
                                    required property string itemId
                                    required property int sourceRow
                                    required property string target
                                    required property string detail
                                    required property string result
                                    required property string duration
                                    required property string stepCode
                                    readonly property bool riskStoppedRow: !!(root.taskBackend && root.taskBackend.riskStopItemId === itemId)
                                    objectName: "taskQueueRow-" + index
                                    width: queueList.width; height: 40
                                    color: riskStoppedRow || result === "error" ? WxTheme.clDangerSoft
                                        : result === "unknown" ? WxTheme.clWarningSoft : result === "working" ? WxTheme.clBgSelected
                                        : index % 2 ? WxTheme.clBgSecondary : WxTheme.clBgPrimary
                                    Rectangle { width: 3; height: parent.height; visible: queueRow.riskStoppedRow || queueRow.result === "working"; color: queueRow.riskStoppedRow ? WxTheme.clDangerNew : WxTheme.clPrimary }
                                    Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: WxTheme.clSurfaceBorder }
                                    RowLayout {
                                        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 8
                                        Text {
                                            text: String(queueRow.sourceRow > 0 ? queueRow.sourceRow : queueRow.index + 1).padStart(2, "0")
                                            textFormat: Text.PlainText; Layout.preferredWidth: 54
                                            color: queueRow.riskStoppedRow ? WxTheme.clDangerNew : WxTheme.clTextSecondary
                                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal; elide: Text.ElideRight
                                            maximumLineCount: 1
                                        }
                                        Text {
                                            objectName: "taskQueueTarget-" + queueRow.index
                                            Accessible.role: Accessible.StaticText; Accessible.name: text
                                            text: queueRow.target; textFormat: Text.PlainText; Layout.preferredWidth: 164
                                            elide: Text.ElideRight; color: WxTheme.clTextPrimary
                                            maximumLineCount: 1
                                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal
                                        }
                                        Text {
                                            objectName: "taskQueueDetail-" + queueRow.index
                                            Accessible.role: Accessible.StaticText; Accessible.name: text
                                            text: (queueRow.result === "error" || queueRow.result === "unknown") && root.taskBackend
                                                ? root.taskBackend.stepLabel(queueRow.stepCode, queueRow.result) + (queueRow.detail ? "：" + queueRow.detail : "") : queueRow.detail
                                            textFormat: Text.PlainText; Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight
                                            maximumLineCount: 1
                                            color: queueRow.result === "error" ? WxTheme.clDangerNew : queueRow.result === "unknown" ? WxTheme.clWarningText : WxTheme.clTextSecondary
                                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal
                                        }
                                        Rectangle {
                                            objectName: "taskQueueResult-" + queueRow.index
                                            Layout.preferredWidth: 82; Layout.preferredHeight: 24; radius: 4
                                            color: queueRow.result === "success" ? WxTheme.clSuccessSoft
                                                : queueRow.result === "error" ? WxTheme.clDangerSoft : queueRow.result === "unknown" ? WxTheme.clWarningSoft
                                                : queueRow.result === "working" ? WxTheme.clInfoSoft : WxTheme.clNeutralSoft
                                            Text {
                                                anchors.centerIn: parent
                                                text: queueRow.riskStoppedRow ? (root.taskBackend.riskStopKind === "friend_frequency" ? "频繁限制" : "风控停止")
                                                    : queueRow.result === "success" ? (taskKind === "friend_add" ? (root.friendPreflightMode ? "预检完成" : "已提交") : "成功")
                                                    : queueRow.result === "error" ? "异常" : queueRow.result === "unknown" ? "结果未知"
                                                    : queueRow.result === "working" ? "执行中" : queueRow.result === "stopped" ? "已停止" : "等待中"
                                                textFormat: Text.PlainText
                                                color: queueRow.result === "success" ? WxTheme.clSuccessText
                                                    : queueRow.result === "error" ? WxTheme.clDangerNew : queueRow.result === "unknown" ? WxTheme.clWarningText
                                                    : queueRow.result === "working" ? WxTheme.clInfo : WxTheme.clTextSecondary
                                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall; font.bold: true
                                            }
                                        }
                                        Text {
                                            text: queueRow.duration; textFormat: Text.PlainText; Layout.preferredWidth: 64
                                            color: WxTheme.clTextSecondary
                                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                            horizontalAlignment: Text.AlignRight; elide: Text.ElideRight
                                            maximumLineCount: 1
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Rectangle {
                objectName: "taskStatusSidebar"
                Layout.fillWidth: true
                Layout.preferredHeight: stageBar.height + runtimeLogList.Layout.preferredHeight + statusScroll.Layout.preferredHeight
                color: WxTheme.clBgSecondary
                ColumnLayout {
                    anchors.fill: parent; spacing: 0
                    Rectangle {
                        id: stageBar
                        objectName: "taskStageBar"
                        Layout.fillWidth: true; Layout.preferredHeight: root.width >= 1000 ? 80 : 104
                        color: WxTheme.clBgSecondary; border.color: WxTheme.clSurfaceBorder
                        ColumnLayout {
                            anchors.fill: parent; anchors.leftMargin: 24; anchors.rightMargin: 24
                            anchors.topMargin: 8; anchors.bottomMargin: 8; spacing: 4
                            Text {
                                visible: root.width < 1000
                                Layout.fillWidth: true; Layout.preferredHeight: 20; Layout.minimumWidth: 0
                                text: root.displayTarget || "等待处理项目"; textFormat: Text.PlainText
                                color: WxTheme.clTextPrimary; elide: Text.ElideRight
                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal
                            }
                        RowLayout {
                            Layout.fillWidth: true; Layout.preferredHeight: 36; spacing: 8
                            Text {
                                id: currentAction
                                objectName: "taskCurrentAction"
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: (root.width >= 1000 && root.displayTarget ? root.displayTarget + " · " : "")
                                    + (root.stepIndex(root.displayStepCode) >= 0 ? root.steps[root.stepIndex(root.displayStepCode)][1] : "等待处理")
                                    + (root.displayStepCode ? " · " + root.stateLabel(root.displayState) : "")
                                textFormat: Text.PlainText; elide: Text.ElideRight
                                color: root.displayState === "error" || root.displayState === "unknown" ? root.stateColor(root.displayState) : WxTheme.clTextPrimary
                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal
                                ToolTip.visible: actionHover.hovered && truncated
                                ToolTip.text: text + (root.presentation.detail ? "\n" + root.presentation.detail : "")
                                HoverHandler { id: actionHover }
                            }
                            WxButton {
                                objectName: "taskStepsToggleButton"
                                Accessible.name: "当前步骤"
                                text: "步骤"; iconName: "arrow_down"; quiet: true
                                font.pixelSize: WxTheme.fontSizeSmall
                                checkable: true; checked: root.stepsExpanded
                                onClicked: root.stepsExpanded = !root.stepsExpanded
                            }
                            WxButton {
                                objectName: "taskLogToggleButton"
                                Accessible.name: "运行日志"
                                text: "运行日志"; iconName: "arrow_down"; quiet: true
                                font.pixelSize: WxTheme.fontSizeSmall
                                checkable: true; checked: root.logsExpanded
                                onClicked: root.logsExpanded = !root.logsExpanded
                            }
                            Text { text: String(runtimeLogList.count); textFormat: Text.PlainText; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                            WxButton {
                                objectName: "taskExportDiagnosticsButton"
                                Accessible.name: "导出脱敏诊断包"
                                iconName: "file"; tooltipText: "导出脱敏诊断包"; quiet: true
                                enabled: !!root.taskBackend
                                onClicked: if (root.taskBackend) diagnosticsDialog.open()
                            }
                            WxButton {
                                objectName: "taskExportResultsButton"
                                Accessible.name: "导出任务结果"
                                iconName: "export"; tooltipText: "导出任务结果"; quiet: true
                                enabled: !!root.taskBackend
                                onClicked: if (root.taskBackend) exportDialog.open()
                            }
                        }
                            RowLayout {
                                Layout.fillWidth: true; Layout.preferredHeight: 24; spacing: 12
                                Repeater {
                                    model: root.stages
                                    delegate: RowLayout {
                                        required property int index
                                        required property var modelData
                                        objectName: "taskStage-" + index
                                        readonly property string stageStatus: root.stageState(modelData)
                                        Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 8
                                        Rectangle {
                                            Layout.preferredWidth: 20; Layout.preferredHeight: 20; radius: 10
                                            color: "transparent"
                                            border.width: stageStatus === "success" || stageStatus === "error" ? 0 : 1
                                            border.color: root.stateColor(stageStatus)
                                            WxIcon {
                                                anchors.centerIn: parent; iconSize: 18; hoverScale: false
                                                visible: stageStatus === "success" || stageStatus === "error"
                                                iconSource: "../icons/" + (stageStatus === "success" ? "check" : "close") + ".svg"
                                                iconColor: root.stateColor(stageStatus)
                                            }
                                            Text {
                                                anchors.centerIn: parent; visible: stageStatus !== "success" && stageStatus !== "error"
                                                text: stageStatus === "unknown" ? "?" : String(index + 1)
                                                color: root.stateColor(stageStatus); font.family: WxTheme.fontFamily; font.pixelSize: 12
                                            }
                                        }
                                        Text {
                                            text: modelData[0]; textFormat: Text.PlainText
                                            color: stageStatus === "pending" ? WxTheme.clTextHint : WxTheme.clTextPrimary
                                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                        }
                                        Rectangle {
                                            Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredHeight: 1
                                            visible: index < 3; color: stageStatus === "success" ? WxTheme.clSuccessText : WxTheme.clSurfaceBorder
                                        }
                                    }
                                }
                            }
                        }
                    }
                    ListView {
                        id: runtimeLogList
                        objectName: "taskRuntimeLogList"
                        Accessible.name: "运行日志"
                        visible: root.logsExpanded
                        Layout.fillWidth: true; Layout.minimumHeight: 0
                        Layout.preferredHeight: visible ? Math.min(156, root.height * 0.2,
                            root.drawerBudget * (root.stepsExpanded ? 0.5 : 1)) : 0
                        model: root.taskBackend ? root.taskBackend.runtimeLogs : null
                        clip: true
                        ScrollBar.vertical: WxScrollBar { objectName: "taskLogScrollBar"; policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            id: logRow
                            required property int index
                            required property string timestamp
                            required property string localTime
                            required property string level
                            required property string message
                            required property string stepCode
                            width: runtimeLogList.width; height: logMessage.implicitHeight + 14
                            color: WxTheme.clBgPrimary
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                Text { text: logRow.localTime; textFormat: Text.PlainText; Layout.preferredWidth: 62; Layout.alignment: Qt.AlignTop; topPadding: 7; color: WxTheme.clTextHint; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                Text { text: logRow.level === "error" ? "异常" : logRow.level === "warning" ? "警告" : "状态"; textFormat: Text.PlainText; Layout.preferredWidth: 32; Layout.alignment: Qt.AlignTop; topPadding: 7; color: logRow.level === "error" ? WxTheme.clDangerNew : logRow.level === "warning" ? WxTheme.clWarningText : WxTheme.clSuccessText; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                Text {
                                    id: logMessage
                                    objectName: "taskLogMessage-" + logRow.index
                                    Accessible.role: Accessible.StaticText; Accessible.name: text
                                    text: logRow.message; textFormat: Text.PlainText
                                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                                    color: WxTheme.clTextSecondary
                                    font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                }
                            }
                        }
                    }
                    ScrollView {
                        id: statusScroll
                        objectName: "taskStatusScroll"
                        visible: root.stepsExpanded
                        Layout.fillWidth: true; Layout.minimumHeight: 0
                        Layout.preferredHeight: visible ? Math.min(root.height < 720 ? 160 : 200,
                            inspectorContent.implicitHeight + 24, root.drawerBudget * (root.logsExpanded ? 0.5 : 1)) : 0
                        padding: 12; leftPadding: 24; rightPadding: 24
                        clip: true
                        contentWidth: availableWidth
                        ScrollBar.horizontal: WxScrollBar { policy: ScrollBar.AlwaysOff }
                        ScrollBar.vertical: WxScrollBar { policy: ScrollBar.AsNeeded }
                        ColumnLayout {
                            id: inspectorContent
                            width: statusScroll.availableWidth; spacing: 12
                            Text {
                                Layout.fillWidth: true
                                text: taskKind === "message_send" ? "消息发送状态" : root.friendPreflightMode ? "好友表单预检状态" : "好友申请状态"
                                textFormat: Text.PlainText; color: WxTheme.clTextPrimary
                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal; font.bold: true
                                elide: Text.ElideRight
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                spacing: 16
                                ColumnLayout {
                                    id: stepList
                                    objectName: "taskStepList"
                                    readonly property int columns: 1
                                    Layout.fillWidth: true; Layout.minimumWidth: 0
                                    spacing: 0
                                    Repeater {
                                      id: detailSteps
                                      model: root.steps
                                      delegate: Item {
                                        id: stepRow
                                        required property int index
                                        required property var modelData
                                        objectName: "taskStep-" + index
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 40 + (stepError.visible ? stepError.implicitHeight + 8 : 0)
                                        readonly property string stepState: root.stateFor(modelData[0])
                                        readonly property bool completed: stepState === "success"
                                        readonly property bool activeStep: modelData[0] === root.displayStepCode
                                        readonly property bool failedStep: stepState === "error"
                                        Rectangle {
                                            objectName: "taskStepConnector-" + index
                                            x: 10; y: 30; width: 1; height: parent.height - 18
                                            visible: index < root.steps.length - 1
                                            color: completed ? WxTheme.clSuccessText : WxTheme.clSurfaceBorder
                                        }
                                        Rectangle {
                                            id: stepNode
                                            objectName: "taskStepNode-" + index
                                            x: 0; y: 10; width: 20; height: 20; radius: 10
                                            color: "transparent"
                                            border.width: completed || failedStep ? 0 : 1
                                            border.color: root.stateColor(stepRow.stepState)
                                            WxIcon {
                                                anchors.centerIn: parent; iconSize: 20; hoverScale: false
                                                visible: stepRow.completed || stepRow.failedStep
                                                iconSource: "../icons/" + (stepRow.completed ? "check" : "close") + ".svg"
                                                iconColor: root.stateColor(stepRow.stepState)
                                            }
                                            Text {
                                                anchors.centerIn: parent; visible: !stepRow.completed && !stepRow.failedStep
                                                text: stepRow.stepState === "unknown" ? "?" : String(stepRow.index + 1)
                                                color: root.stateColor(stepRow.stepState); font.family: WxTheme.fontFamily; font.pixelSize: 12
                                            }
                                        }
                                        RowLayout {
                                            anchors.left: parent.left; anchors.leftMargin: 32; anchors.right: parent.right
                                            height: 40; spacing: 16
                                            Text {
                                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                                text: stepRow.modelData[1]; textFormat: Text.PlainText; elide: Text.ElideRight
                                                color: stepRow.stepState === "pending" ? WxTheme.clTextHint : WxTheme.clTextPrimary
                                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal
                                                font.bold: stepRow.activeStep
                                            }
                                            Text {
                                                text: root.stateLabel(stepRow.stepState); textFormat: Text.PlainText
                                                color: root.stateColor(stepRow.stepState)
                                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                            }
                                        }
                                        Text {
                                            id: stepError
                                            anchors.left: parent.left; anchors.leftMargin: 32; anchors.right: parent.right; y: 40
                                            visible: stepRow.activeStep && (stepRow.failedStep || stepRow.stepState === "unknown") && !!root.presentation.detail
                                            text: visible ? root.presentation.detail : ""; textFormat: Text.PlainText; wrapMode: Text.Wrap
                                            color: root.stateColor(stepRow.stepState)
                                            font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                        }
                                      }
                                    }
                                }
                                GridLayout {
                                    objectName: "taskHealthSummary"
                                    Layout.fillWidth: true; Layout.minimumWidth: 0
                                    Layout.alignment: Qt.AlignTop
                                    columns: 2; columnSpacing: 8; rowSpacing: 8
                                    Text { text: "Agent 进程"; textFormat: Text.PlainText; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text { text: root.agentBackend && root.agentBackend.connected ? "响应正常" : "未连接"; textFormat: Text.PlainText; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: WxTheme.clTextPrimary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text { text: "自动化会话"; textFormat: Text.PlainText; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text {
                                        objectName: "taskSessionHealth"
                                        Accessible.role: Accessible.StaticText; Accessible.name: text
                                        Layout.fillWidth: true; Layout.minimumWidth: 0
                                        text: root.taskBackend && root.taskBackend.automationStatus ? root.taskBackend.automationStatus
                                            : root.agentBackend && root.agentBackend.automationReady ? "已就绪 · 第 " + root.agentBackend.sessionGeneration + " 代"
                                            : root.agentBackend && root.agentBackend.canStartTask ? "会话待恢复" : "未就绪"
                                        textFormat: Text.PlainText; color: WxTheme.clTextPrimary
                                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                        horizontalAlignment: Text.AlignRight; wrapMode: Text.Wrap
                                    }
                                    Text { text: "微信窗口"; textFormat: Text.PlainText; color: WxTheme.clTextSecondary; font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall }
                                    Text {
                                        objectName: "taskWindowHealth"
                                        Accessible.role: Accessible.StaticText; Accessible.name: text
                                        Layout.fillWidth: true; Layout.minimumWidth: 0
                                        text: !root.agentBackend || !root.agentBackend.processDetected ? "未连接"
                                            : !root.agentBackend.windowResponsive ? "无响应" : root.taskBackend && root.taskBackend.taskWindowReady ? "任务窗口正常"
                                            : !root.agentBackend.windowEnabled || root.agentBackend.blockingWindow ? "被阻挡"
                                            : root.agentBackend.canStartTask && !root.agentBackend.automationReady ? "待恢复" : "响应正常"
                                        textFormat: Text.PlainText
                                        color: root.agentBackend && root.agentBackend.windowResponsive
                                            && ((root.taskBackend && root.taskBackend.taskWindowReady) || (root.agentBackend.windowEnabled && !root.agentBackend.blockingWindow))
                                            ? WxTheme.clTextPrimary : WxTheme.clDangerNew
                                        font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall
                                        horizontalAlignment: Text.AlignRight; wrapMode: Text.Wrap
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true; visible: !!(root.taskBackend && root.taskBackend.retryMaxAttempts > 1)
                                text: root.taskBackend ? "重试决策 " + root.taskBackend.retryAttempt + " / " + root.taskBackend.retryMaxAttempts + " · " + root.taskBackend.retryLevel : ""
                                textFormat: Text.PlainText; color: WxTheme.clTextSecondary
                                font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeSmall; wrapMode: Text.Wrap
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            id: taskFooter
            objectName: "taskFooter"
            Layout.fillWidth: true; Layout.preferredHeight: 48
            color: WxTheme.clBgWindow; border.color: WxTheme.clSurfaceBorder
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 24; anchors.rightMargin: 24; spacing: 8
                Text {
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    text: root.taskBackend && root.taskBackend.active
                        ? (taskKind === "message_send" ? "消息群发进行中" : root.friendPreflightMode ? "好友表单预检进行中" : "好友申请提交进行中")
                        : (root.taskBackend && root.taskBackend.phase === "error" ? "任务失败" : "任务已结束")
                    textFormat: Text.PlainText; color: WxTheme.clTextPrimary
                    font.family: WxTheme.fontFamily; font.pixelSize: WxTheme.fontSizeNormal; font.bold: true; elide: Text.ElideRight
                }
                WxButton {
                    objectName: "taskPauseButton"
                    Accessible.name: text
                    text: root.taskBackend && root.taskBackend.phase === "paused" ? "继续" : "暂停"
                    iconName: root.taskBackend && root.taskBackend.phase === "paused" ? "play" : "pause"
                    enabled: !!(root.taskBackend && root.taskBackend.active && (root.taskBackend.phase === "running" || root.taskBackend.phase === "paused"))
                    onClicked: {
                        if (!root.taskBackend || !root.taskBackend.active) return
                        if (root.taskBackend.phase === "paused") root.taskBackend.resume()
                        else if (root.taskBackend.phase === "running") root.taskBackend.pause()
                    }
                }
                WxButton {
                    objectName: "taskStopButton"
                    Accessible.name: root.taskBackend && root.taskBackend.acceptanceEnabled ? "taskStopButton" : text
                    text: "停止任务"; iconName: "stop"; danger: true
                    enabled: !!(root.taskBackend && root.taskBackend.active)
                    onClicked: if (root.taskBackend && root.taskBackend.active) root.taskBackend.stop()
                }
            }
        }
    }
    FileDialog {
        id: exportDialog
        objectName: "taskExportResultsDialog"
        title: "导出任务结果"; fileMode: FileDialog.SaveFile
        nameFilters: ["CSV 文件 (*.csv)"]; defaultSuffix: "csv"
        onAccepted: if (root.taskBackend) root.taskBackend.exportResults(selectedFile)
    }
    FileDialog {
        id: diagnosticsDialog
        objectName: "taskExportDiagnosticsDialog"
        title: "导出脱敏诊断包"; fileMode: FileDialog.SaveFile
        nameFilters: ["ZIP 压缩包 (*.zip)"]; defaultSuffix: "zip"
        onAccepted: if (root.taskBackend) root.taskBackend.exportDiagnostics(selectedFile)
    }
}
