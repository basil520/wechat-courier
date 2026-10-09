import QtQuick
import QtQuick.Controls.Basic
import "../theme"

Item {
    id: root
    default property alias panelData: persistentContent.data
    property real workspaceWidth: workspaceItem ? workspaceItem.width : 0
    property Item workspaceItem: parent
    property int dockWidth: 228
    property int floatingWidth: 280
    property string side: "left"
    property bool defaultOpenWhenWide: true
    property Item triggerItem: null
    property Item initialFocusItem: null
    property int preferredOpen: -1
    property bool focusInsidePanel: false
    property Item lastFocusedItem: null
    property bool userFocusRequested: false
    property var peerPanels: []
    property int openOrder: 0
    property point workspaceOrigin: Qt.point(0, 0)
    readonly property bool floating: workspaceWidth < 1000
    readonly property bool expanded: preferredOpen < 0 ? defaultOpenWhenWide && !floating : preferredOpen === 1
    readonly property bool docked: expanded && !floating
    readonly property bool popupVisible: floatingPopup.visible
    implicitWidth: docked ? dockWidth : 0
    Component.onCompleted: Qt.callLater(function() {
        root.focusInsidePanel = root.panelHasFocus()
        root.updateOrigin()
    })
    onWorkspaceWidthChanged: Qt.callLater(root.updateOrigin)
    onFloatingChanged: {
        if (expanded && focusInsidePanel) Qt.callLater(root.focusPanel)
    }

    onExpandedChanged: {
        if (!expanded && (focusInsidePanel || panelHasFocus())) {
            persistentContent.focus = false
            focusInsidePanel = false
            restoreTriggerFocus()
        }
    }
    onVisibleChanged: {
        if (!visible && panelHasFocus()) persistentContent.focus = false
    }

    function panelHasFocus() {
        var item = root.Window.window ? root.Window.window.activeFocusItem : null
        while (item) {
            if (item === persistentContent) return true
            item = item.parent
        }
        return false
    }

    function updateOrigin() {
        if (root.workspaceItem && Overlay.overlay)
            workspaceOrigin = root.workspaceItem.mapToItem(Overlay.overlay, 0, 0)
    }
    function topFloatingPanel() {
        var top = root.visible && root.expanded && root.floating ? root : null
        for (var i = 0; i < peerPanels.length; ++i) {
            var panel = peerPanels[i]
            if (panel !== root && panel.visible && panel.expanded && panel.floating
                    && (!top || panel.openOrder > top.openOrder)) top = panel
        }
        return top
    }
    function focusPanel() {
        if (!root.visible || !root.expanded) return
        if (root.floating) floatingPopup.forceActiveFocus()
        var target = root.lastFocusedItem || root.initialFocusItem
        if (target && target.visible && target.enabled) target.forceActiveFocus()
        root.userFocusRequested = false
    }

    Connections {
        target: root.workspaceItem
        function onXChanged() { Qt.callLater(root.updateOrigin) }
        function onYChanged() { Qt.callLater(root.updateOrigin) }
        function onWidthChanged() { Qt.callLater(root.updateOrigin) }
        function onHeightChanged() { Qt.callLater(root.updateOrigin) }
    }

    Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() {
            if (root.expanded && root.visible && root.panelHasFocus()) {
                root.focusInsidePanel = true
                root.lastFocusedItem = root.Window.window.activeFocusItem
            }
            // Visibility changes temporarily focus the root before expanded changes.
            Qt.callLater(function() {
                if (root.expanded && root.visible) root.focusInsidePanel = root.panelHasFocus()
            })
        }
    }

    function restoreTriggerFocus() {
        Qt.callLater(function() {
            var remaining = root.topFloatingPanel()
            if (remaining && remaining !== root) remaining.focusPanel()
            else if (root.triggerItem && root.triggerItem.visible && root.triggerItem.enabled)
                root.triggerItem.forceActiveFocus()
        })
    }
    function toggle(trigger) {
        if (trigger) triggerItem = trigger
        userFocusRequested = !expanded
        if (userFocusRequested) {
            var order = openOrder
            for (var i = 0; i < peerPanels.length; ++i) order = Math.max(order, peerPanels[i].openOrder)
            openOrder = order + 1
        }
        preferredOpen = expanded ? 0 : 1
        if (expanded) Qt.callLater(root.focusPanel)
        else restoreTriggerFocus()
    }
    function closePanel() {
        userFocusRequested = false
        preferredOpen = 0
        restoreTriggerFocus()
    }
    function resetPreference() { preferredOpen = -1 }

    data: [
        Item {
            id: inlineHost
            anchors.fill: parent
            visible: root.docked
        },
        FocusScope {
            id: persistentContent
            // Reparent the same content, rather than recreate editor/model instances.
            parent: root.floating && root.expanded ? floatingHost : inlineHost
            anchors.fill: parent
            visible: root.expanded
        },
        Popup {
            id: floatingPopup
            objectName: root.objectName + "Popup"
            parent: root.workspaceItem || Overlay.overlay
            visible: root.visible && root.expanded && root.floating
            modal: false
            dim: true
            focus: false
            z: root.openOrder
            padding: 0
            closePolicy: Popup.CloseOnEscape
            width: Math.min(root.floatingWidth, parent ? parent.width - 32 : root.floatingWidth)
            height: Math.max(36, parent ? parent.height - 32 : 500)
            x: root.side === "right" && parent ? parent.width - width - 16 : 16
            y: 16
            contentItem: Item { id: floatingHost }
            background: Rectangle {
                color: WxTheme.clBgPrimary
                radius: 8
                border.color: WxTheme.clBorderStrong
            }
            Overlay.modeless: Item {
                Rectangle {
                    objectName: root.objectName + "Scrim"
                    visible: root.topFloatingPanel() === root
                    x: root.workspaceOrigin.x
                    y: root.workspaceOrigin.y
                    width: root.workspaceItem ? root.workspaceItem.width : 0
                    height: root.workspaceItem ? root.workspaceItem.height : 0
                    color: WxTheme.isDark ? "#55000000" : "#30172230"
                    MouseArea { anchors.fill: parent; onClicked: root.closePanel() }
                }
            }
            onOpened: Qt.callLater(function() {
                root.updateOrigin()
                if (floatingPopup.opened && (root.userFocusRequested || root.focusInsidePanel))
                    root.focusPanel()
            })
            onClosed: {
                if (root.visible && root.expanded && root.floating)
                    root.closePanel()
            }
        }
    ]
}
