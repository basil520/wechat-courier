import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtCore
import Qt.labs.qmlmodels
import QtTest
import "../../qml/components"
import "../../qml/theme"

TestCase {
    id: testCase
    name: "ObjectContactLayout"
    when: windowShown
    visible: true
    width: host.width
    height: host.height
    property var workspace: null
    readonly property var contactController: contacts

    TableModel {
        id: rowsModel
        TableModelColumn { display: "nickname" }
        TableModelColumn { display: "remark" }
        TableModelColumn { display: "phone" }
        TableModelColumn { display: "username" }
        TableModelColumn { display: "alias" }
        TableModelColumn { display: "description" }
    }

    QtObject {
        id: contacts
        property var accounts: []
        property string selectedAccountId: ""
        property string sourceDirectory: "D:/fixture"
        property var model: null
        property string keyword: ""
        property bool includeSpecial: false
        property int totalCount: 0
        property int visibleCount: 0
        property bool busy: false
        property bool canRead: true
        property bool operationBlocked: false
        property string phase: "idle"
        property string statusText: "Ready"
        property string errorMessage: ""
        property string elapsedText: "00:00"
        property bool requiresElevation: false
        property var lastExportPaths: []
        property string exportFormat: "xlsx"
        property var calls: []
        signal overwriteRequested(var listPaths)
        function record(command, args) { calls = calls.concat([{command: command, args: args || []}]) }
        function refreshAccounts() { record("refresh") }
        function detectSourceDirectory() { record("detect") }
        function readContacts() { record("read") }
        function readAsAdministrator() { record("elevation") }
        function cancel() { record("cancel") }
        function clear() { record("clear") }
        function sort(column, ascending) { record("sort", [column, ascending]) }
        function copyCell(row, column) { record("copy", [row, column]) }
        function exportContacts(format, targetUrl, overwrite) { record("export", [format, targetUrl, overwrite]) }
        function confirmOverwrite() { record("overwrite") }
        function openExportFolder() { record("folder") }
    }

    QtObject { id: backend; property var contacts: testCase.contactController }
    Item { id: host; width: 1104; height: 780 }
    Component { id: workspaceComponent; ContactWorkspace { anchors.fill: parent } }

    function control(name) {
        var item = findChild(workspace, name)
        if (!item) {
            var selector = findChild(workspace, "contactAccountSelector")
            if (selector) item = findChild(selector, name)
        }
        verify(item !== null, name + " must exist")
        return item
    }

    function click(name) {
        host.Window.window.requestActivate()
        wait(20)
        var item = control(name)
        mouseClick(item, item.width / 2, item.height / 2, Qt.LeftButton)
    }

    function point(item) { return item.mapToItem(workspace, 0, 0) }

    function fits(name) {
        var item = control(name)
        var p = point(item)
        verify(item.width > 0 && item.height > 0, name + " has stable dimensions")
        verify(p.x >= 0 && p.y >= 0, name + " begins inside workspace")
        verify(p.x + item.width <= workspace.width + 1, name + " fits horizontally")
        verify(p.y + item.height <= workspace.height + 1, name + " fits vertically")
    }

    function loadRows(count) {
        var rows = []
        for (var i = 0; i < count; ++i)
            rows.push({nickname: "Fixture " + i, remark: "Remark " + i, phone: "100" + i,
                       username: "fixture_" + i, alias: "alias_" + i, description: "Description " + i})
        rowsModel.rows = rows
        contacts.model = rowsModel
        contacts.totalCount = count
        contacts.visibleCount = count
        wait(50)
    }

    function init() {
        WxTheme.isDark = false
        host.width = 1104
        host.height = 780
        contacts.accounts = [
            {accountId: "fixture_a", label: "Account A", directory: "D:/fixture/a"},
            {accountId: "fixture_b", label: "Account B", directory: "D:/fixture/b"}
        ]
        contacts.selectedAccountId = "fixture_a"
        contacts.sourceDirectory = "D:/fixture"
        contacts.model = null
        contacts.keyword = ""
        contacts.includeSpecial = false
        contacts.totalCount = 0
        contacts.visibleCount = 0
        contacts.busy = false
        contacts.canRead = true
        contacts.operationBlocked = false
        contacts.phase = "idle"
        contacts.statusText = "Ready"
        contacts.errorMessage = ""
        contacts.elapsedText = "00:00"
        contacts.requiresElevation = false
        contacts.lastExportPaths = []
        contacts.exportFormat = "xlsx"
        contacts.calls = []
        rowsModel.rows = []
        workspace = createTemporaryObject(workspaceComponent, host, {appBackend: backend})
        verify(workspace !== null)
        wait(50)
    }

    function cleanup() {
        if (!workspace) return
        var pane = findChild(workspace, "contactAccountPane")
        if (pane) pane.closePanel()
        control("contactExportConfirmDialog").close()
        control("contactOverwriteDialog").close()
        WxTheme.isDark = false
        workspace = null
    }

    function test_wide_accounts_dock_beside_compact_tools_data() {
        return [{tag: "boundary", width: 1000}, {tag: "1320-with-navigation", width: 1104},
                {tag: "wide", width: 1560}]
    }

    function test_wide_accounts_dock_beside_compact_tools(data) {
        host.width = data.width
        wait(60)
        var pane = control("contactAccountPane")
        verify(pane.expanded && pane.docked && !pane.floating)
        compare(pane.width, 228)
        compare(point(pane).x, 0)
        compare(point(pane).y, 80)
        compare(control("contactPageHeader").height, 80)
        compare(control("contactSourcePanel").visible, false)
        var toolbar = control("contactToolbar")
        compare(toolbar.height, 60)
        compare(point(toolbar).x, 228)
        compare(point(control("contactTableSurface")).y, point(toolbar).y + toolbar.height)
        for (var name of ["contactSearchContainer", "contactSpecialCheckBox", "contactCountLabel", "contactReadButton"])
            fits(name)
        var search = control("contactSearchContainer")
        var special = control("contactSpecialCheckBox")
        var count = control("contactCountLabel")
        var read = control("contactReadButton")
        verify(point(search).x + search.width <= point(special).x)
        verify(point(special).x + special.width <= point(count).x)
        verify(point(count).x + count.width <= point(read).x)
        compare(search.height, 36)
        compare(read.height, 36)
        compare(contacts.calls.length, 0)
    }

    function test_narrow_accounts_default_closed_data() {
        return [{tag: "boundary", width: 999}, {tag: "960-with-navigation", width: 744},
                {tag: "small", width: 640}]
    }

    function test_narrow_accounts_default_closed(data) {
        host.width = data.width
        wait(60)
        var pane = control("contactAccountPane")
        verify(pane.floating && !pane.expanded && !pane.docked)
        compare(pane.width, 0)
        compare(point(control("contactToolbar")).x, 0)
        compare(control("contactToolbar").height, 60)
        for (var name of ["contactAccountToggleButton", "contactSearchField", "contactSpecialCheckBox",
                         "contactCountLabel", "contactReadButton", "contactExportButton"])
            fits(name)
    }

    function test_account_list_uses_only_controller_identity_and_updates_selection() {
        var selector = control("contactAccountSelector")
        compare(selector.count, 2)
        compare(control("contactAccountLabel-0").text, "Account A")
        compare(control("contactAccountId-0").text, "fixture_a")
        compare(selector.currentIndex, 0)
        verify(control("contactAccountItem-0").checked)
        click("contactAccountItem-1")
        compare(contacts.selectedAccountId, "fixture_b")
        compare(selector.currentIndex, 1)
        verify(control("contactAccountItem-1").checked)
        verify(!control("contactAccountItem-0").checked)
        contacts.selectedAccountId = "fixture_a"
        tryCompare(selector, "currentIndex", 0)
        contacts.accounts = [{accountId: "raw_id", label: '<b>literal account</b>', directory: "D:/fixture/raw"}]
        contacts.selectedAccountId = "raw_id"
        tryCompare(control("contactAccountLabel-0"), "text", '<b>literal account</b>')
        compare(control("contactAccountLabel-0").textFormat, Text.PlainText)
        compare(control("contactAccountId-0").text, "raw_id")
        compare(contacts.calls.length, 0)
        contacts.accounts = [{accountId: "unknown_label", label: "", directory: "D:/fixture/unknown"}]
        contacts.selectedAccountId = "unknown_label"
        tryCompare(control("contactAccountLabel-0"), "text", "unknown_label")
    }

    function test_busy_account_selection_and_refresh_remain_guarded() {
        contacts.busy = true
        tryCompare(control("contactAccountSelector"), "enabled", false)
        click("contactAccountItem-1")
        click("contactRefreshButton")
        compare(contacts.selectedAccountId, "fixture_a")
        compare(contacts.calls.length, 0)
        contacts.busy = false
        click("contactRefreshButton")
        compare(contacts.calls.length, 1)
        compare(contacts.calls[0].command, "refresh")
    }

    function test_manual_preference_and_same_controls_survive_width_changes() {
        loadRows(80)
        var pane = control("contactAccountPane")
        var selector = control("contactAccountSelector")
        var search = control("contactSearchField")
        var table = control("contactTable")
        contacts.keyword = "retained draft"
        contacts.includeSpecial = true
        table.contentY = 400
        click("contactAccountToggleButton")
        tryCompare(pane, "expanded", false)
        for (var width of [744, 1320, 999, 1000]) {
            host.width = width
            wait(60)
            compare(pane.expanded, false)
            compare(pane.width, 0)
            compare(control("contactAccountSelector"), selector)
            compare(control("contactSearchField"), search)
            compare(control("contactTable"), table)
            compare(search.text, "retained draft")
            compare(table.contentY, 400)
        }
        click("contactAccountToggleButton")
        tryCompare(pane, "docked", true)
        host.width = 744
        wait(60)
        verify(pane.expanded && pane.floating && !pane.docked)
        compare(control("contactAccountSelector"), selector)
        compare(contacts.keyword, "retained draft")
        compare(contacts.includeSpecial, true)
        host.width = 1104
        tryCompare(pane, "docked", true)
        compare(contacts.calls.length, 0)
    }

    function test_narrow_popup_insets_focus_escape_and_outside_dismissal() {
        host.width = 744
        wait(60)
        click("contactAccountToggleButton")
        var pane = control("contactAccountPane")
        var popup = control("contactAccountPanePopup")
        tryCompare(popup, "opened", true)
        compare(popup.width, 280)
        compare(popup.x, 16)
        compare(popup.y, 16)
        compare(popup.height, control("contactBody").height - 32)
        tryCompare(control("contactAccountSelector"), "activeFocus", true)
        keyClick(Qt.Key_Escape)
        tryCompare(pane, "expanded", false)
        tryCompare(control("contactAccountToggleButton"), "activeFocus", true)
        click("contactAccountToggleButton")
        tryCompare(popup, "opened", true)
        mouseClick(workspace, workspace.width - 16, 220, Qt.LeftButton)
        tryCompare(pane, "expanded", false)
        tryCompare(control("contactAccountToggleButton"), "activeFocus", true)
        host.width = 1104
        wait(50)
        compare(pane.expanded, false)
    }

    function test_account_keyboard_navigation_and_floating_close() {
        host.width = 744
        wait(50)
        click("contactAccountToggleButton")
        var selector = control("contactAccountSelector")
        tryCompare(selector, "activeFocus", true)
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_Return)
        tryCompare(contacts, "selectedAccountId", "fixture_b")
        compare(contacts.calls.length, 0)
        click("contactAccountCloseButton")
        tryCompare(control("contactAccountPane"), "expanded", false)
        tryCompare(control("contactAccountToggleButton"), "activeFocus", true)
    }

    function test_created_narrow_popup_instantiates_the_account_list() {
        workspace.destroy()
        host.width = 744
        workspace = createTemporaryObject(workspaceComponent, host, {appBackend: backend})
        verify(workspace !== null)
        wait(50)
        click("contactAccountToggleButton")
        tryCompare(control("contactAccountPanePopup"), "opened", true)
        var selector = control("contactAccountSelector")
        verify(selector.width > 0 && selector.height > 0)
        tryVerify(function() { return selector.itemAtIndex(0) !== null })
        click("contactAccountItem-1")
        compare(contacts.selectedAccountId, "fixture_b")
        compare(contacts.calls.length, 0)
    }

    function test_header_source_toggle_retains_directory_and_does_not_read() {
        click("contactSourceToggleButton")
        tryCompare(control("contactSourcePanel"), "visible", true)
        var field = control("contactSourceField")
        field.text = "D:/changed fixture"
        field.editingFinished()
        compare(contacts.sourceDirectory, "D:/changed fixture")
        click("contactSourceToggleButton")
        tryCompare(control("contactSourcePanel"), "visible", false)
        click("contactSourceToggleButton")
        compare(field.text, "D:/changed fixture")
        compare(contacts.calls.length, 0)
        contacts.busy = true
        field.text = "D:/blocked"
        field.accepted()
        field.editingFinished()
        compare(contacts.sourceDirectory, "D:/changed fixture")
    }

    function test_six_full_columns_sync_after_resize_scroll_and_reset() {
        loadRows(100)
        var table = control("contactTable")
        for (var width of [1104, 744, 1560, 1000]) {
            host.width = width
            wait(60)
            compare(table.columns, 6)
            compare(table.contentWidth, Math.max(table.width, 1048))
            compare(table.contentHeight, 4000)
            compare(control("contactHeader").height, 40)
            for (var column = 0; column < 6; ++column) {
                table.contentX = column >= 4 ? table.contentWidth - table.width : 0
                wait(20)
                var cell = control("contactCell-0-" + column)
                var header = control("contactHeader-" + column)
                compare(cell.height, 40)
                fuzzyCompare(cell.width, header.width, 1)
                fuzzyCompare(point(cell).x, point(header).x, 1)
            }
        }
        host.width = 744
        wait(50)
        table.contentX = 0
        compare(workspace.columnWidths, [130, 140, 140, 238, 185, 215])
        click("contactHeader-2")
        click("contactHeader-2")
        compare(contacts.calls[0].command, "sort")
        compare(contacts.calls[0].args, [2, true])
        compare(contacts.calls[1].args, [2, false])
        var cell = control("contactCell-0-0")
        contacts.operationBlocked = true
        mouseDoubleClickSequence(cell, 20, 20, Qt.LeftButton)
        compare(contacts.calls.length, 2)
        contacts.operationBlocked = false
        mouseDoubleClickSequence(cell, 20, 20, Qt.LeftButton)
        compare(contacts.calls[2].command, "copy")
        compare(contacts.calls[2].args, [0, 0])
        loadRows(0)
        tryCompare(table, "rows", 0)
        compare(table.contentHeight, 0)
        table.contentX = table.contentWidth - table.width
        wait(30)
        verify(control("contactHeader-5").width > 0)
    }

    function test_filters_counts_and_loading_keep_existing_rows_usable() {
        loadRows(3)
        contacts.busy = true
        contacts.operationBlocked = true
        verify(control("contactSearchField").enabled)
        verify(control("contactSpecialCheckBox").enabled)
        click("contactSpecialCheckBox")
        compare(contacts.includeSpecial, true)
        contacts.keyword = "fixture"
        compare(control("contactSearchField").text, "fixture")
        contacts.visibleCount = 2
        compare(control("contactCountLabel").text, "2 / 3")
        compare(control("contactEmptyState").visible, false)
        compare(control("contactTable").rows, 3)
        click("contactClearSearchButton")
        compare(contacts.keyword, "")
        verify(control("contactReadButton").enabled === false)
        verify(control("contactExportButton").enabled === false)
        contacts.busy = false
        contacts.operationBlocked = false
        click("contactReadButton")
        compare(contacts.calls[0].command, "read")
    }

    function test_empty_account_loading_and_error_states_use_controller_values() {
        contacts.accounts = []
        contacts.selectedAccountId = ""
        contacts.canRead = false
        compare(workspace.emptyState, "no_account")
        compare(control("contactAccountSelector").count, 0)
        click("contactEmptyActionButton")
        compare(control("contactSourcePanel").visible, true)
        contacts.busy = true
        contacts.statusText = "Fixture read progress"
        compare(workspace.emptyState, "loading")
        compare(control("contactEmptyDetail").text, "Fixture read progress")
        contacts.accounts = [{accountId: "fixture", label: "Fixture", directory: "D:/fixture"}]
        contacts.busy = false
        contacts.errorMessage = "Fixture permission failure"
        compare(workspace.emptyState, "error")
        compare(control("contactEmptyDetail").text, "Fixture permission failure")
        contacts.errorMessage = ""
        contacts.phase = "ready"
        compare(workspace.emptyState, "empty")
        loadRows(3)
        contacts.visibleCount = 0
        contacts.keyword = "absent"
        compare(workspace.emptyState, "filtered")
        click("contactEmptyActionButton")
        compare(contacts.keyword, "")
    }

    function test_footer_commands_elevation_and_export_confirmation_remain_explicit() {
        loadRows(3)
        contacts.requiresElevation = true
        contacts.lastExportPaths = ["D:/fixture/export.xlsx"]
        contacts.elapsedText = "00:12"
        contacts.phase = "ready"
        contacts.errorMessage = "Fixture warning"
        var footer = control("contactFooter")
        var elevated = control("contactElevationButton")
        verify(point(elevated).y >= point(footer).y)
        for (var width of [1104, 744, 640]) {
            host.width = width
            wait(50)
            for (var name of ["contactElevationButton", "contactClearButton", "contactOpenExportFolderButton",
                             "contactExportButton", "contactStatusLabel", "contactElapsedLabel"])
                fits(name)
        }
        click("contactElevationButton")
        click("contactClearButton")
        click("contactOpenExportFolderButton")
        compare(contacts.calls.map(function(call) { return call.command }), ["elevation", "clear", "folder"])
        click("contactExportButton")
        tryCompare(control("contactExportConfirmDialog"), "opened", true)
        compare(control("contactExportCountLabel").text, "3 位联系人")
        compare(control("contactSaveDialog").visible, false)
        click("contactExportCancelButton")
        compare(contacts.calls.length, 3)
        contacts.overwriteRequested(["D:/fixture/export.xlsx"])
        tryCompare(control("contactOverwriteDialog"), "visible", true)
        click("contactOverwriteCancelButton")
        compare(contacts.calls.length, 3)
        contacts.overwriteRequested(["D:/fixture/export.xlsx"])
        click("contactOverwriteConfirmButton")
        compare(contacts.calls[3].command, "overwrite")
        contacts.busy = true
        for (var name of ["contactCancelButton", "contactElevationButton", "contactStatusLabel",
                         "contactElapsedLabel", "contactExportButton"])
            fits(name)
        click("contactCancelButton")
        compare(contacts.calls[4].command, "cancel")
        verify(!control("contactElevationButton").enabled)
        verify(!control("contactClearButton").enabled)
        verify(!control("contactExportButton").enabled)
        contacts.operationBlocked = true
        control("contactOverwriteDialog").confirmed()
        compare(contacts.calls.length, 5)
    }

    function test_rendered_surfaces_and_popup_are_visible_data() {
        return [{tag: "1104-light", width: 1104, dark: false},
                {tag: "744-light", width: 744, dark: false},
                {tag: "1104-dark", width: 1104, dark: true},
                {tag: "744-dark", width: 744, dark: true}]
    }

    function test_rendered_surfaces_and_popup_are_visible(data) {
        host.width = data.width
        WxTheme.isDark = data.dark
        loadRows(60)
        wait(60)
        if (data.width < 1000) {
            click("contactAccountToggleButton")
            tryCompare(control("contactAccountPanePopup"), "opened", true)
        }
        var image = grabImage(host.Window.window.contentItem)
        compare(image.width, host.width)
        compare(image.height, host.height)
        var bodyY = point(control("contactBody")).y
        compare(image.pixel(data.width < 1000 ? 32 : 4, bodyY + 32), WxTheme.clBgWindow)
        var directory = String(StandardPaths.writableLocation(StandardPaths.TempLocation))
        if (directory.indexOf("file://") === 0)
            directory = decodeURIComponent(directory.slice(Qt.platform.os === "windows" ? 8 : 7))
        image.save(directory + "/object-contact-" + data.tag + ".png")
    }
}
