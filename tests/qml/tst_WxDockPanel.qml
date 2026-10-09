import QtQuick
import QtQuick.Controls.Basic
import QtTest
import "../../qml/components"

TestCase {
    id: test
    name: "WxDockPanel"
    when: windowShown
    visible: true
    width: 1200
    height: 700
    Item {
        id: workspace
        width: test.width
        height: test.height
        Button { id: trigger; objectName: "panelTrigger"; text: "Open" }
        WxDockPanel {
            id: pane
            objectName: "testPane"
            workspaceWidth: workspace.width
            workspaceItem: workspace
            defaultOpenWhenWide: true
            triggerItem: trigger
            initialFocusItem: editor
            TextField { id: editor; objectName: "persistentEditor"; anchors.fill: parent; text: "draft" }
        }
    }
    function init() {
        test.width = 1200
        pane.resetPreference()
        editor.text = "draft"
        workspace.Window.window.requestActivate()
        wait(50)
    }
    function test_responsive_default_and_persistent_content() {
        verify(pane.docked)
        compare(pane.implicitWidth, 228)
        editor.text = "unsaved input"
        test.width = 744
        wait(50)
        verify(!pane.expanded)
        pane.toggle(trigger)
        wait(50)
        verify(pane.floating)
        verify(pane.expanded)
        compare(editor.text, "unsaved input")
        verify(editor.activeFocus)
        keyClick(Qt.Key_Escape)
        wait(50)
        verify(!pane.expanded)
        verify(trigger.activeFocus)
        test.width = 1200
        wait(50)
        verify(!pane.docked, "Manual close must persist across width changes")
    }
    function test_explicit_open_survives_relocation_and_hidden_workspace() {
        pane.toggle(trigger)
        pane.toggle(trigger)
        test.width = 744
        wait(50)
        verify(pane.expanded)
        workspace.visible = false
        wait(40)
        verify(pane.expanded)
        workspace.visible = true
        wait(40)
        verify(editor.activeFocus)
        test.width = 1200
        wait(50)
        verify(pane.docked)
        compare(editor.text, "draft")
    }
    function test_automatic_collapse_stops_hidden_keyboard_edits() {
        workspace.Window.window.requestActivate()
        editor.forceActiveFocus()
        verify(editor.activeFocus)
        verify(pane.panelHasFocus(), "Focused editor must belong to the panel")
        test.width = 744
        wait(60)
        verify(!pane.expanded)
        keyClick(Qt.Key_X)
        compare(editor.text, "draft")
        verify(!editor.activeFocus)
        verify(trigger.activeFocus)
    }
}
