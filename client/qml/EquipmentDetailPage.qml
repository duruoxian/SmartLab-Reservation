import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F04 设备详情与未来 14 天可预约时段日历 —— M02
PageShell {
    id: root

    property int equipmentId: 0
    property int selectedDayIndex: 0
    property int loadedEquipmentId: 0
    // 已选连续可用槽位的 start 列表（最多 16 格 / 8 小时）。
    property var selectedSlots: []

    signal backRequested()
    signal createReservationRequested()

    readonly property var detail: (equipmentViewModel.detail && equipmentViewModel.detail.id === root.equipmentId)
                                  ? equipmentViewModel.detail : ({})
    // 仅当时段数据确属当前设备时展示，防止切换设备瞬间闪现上一台设备的时段。
    readonly property var slotDays: (equipmentViewModel.slotsEquipmentId === root.equipmentId
                                    && equipmentViewModel.slotDays) ? equipmentViewModel.slotDays : []
    readonly property var currentDay: (selectedDayIndex >= 0 && selectedDayIndex < slotDays.length)
                                      ? slotDays[selectedDayIndex] : null
    readonly property int maxSelectedSlots: 16

    onCurrentDayChanged: root.selectedSlots = []

    function toggleSlot(slot) {
        if (!slot || slot.state !== "available") {
            root.selectedSlots = []
            return
        }
        var current = root.selectedSlots.slice()
        if (current.length === 0) {
            root.selectedSlots = [slot.start]
            return
        }
        var slots = root.currentDay ? root.currentDay.slots : []
        var lastIndex = -1
        var clickIndex = -1
        for (var i = 0; i < slots.length; ++i) {
            if (slots[i].start === current[current.length - 1])
                lastIndex = i
            if (slots[i].start === slot.start)
                clickIndex = i
        }
        if (clickIndex === lastIndex) {
            current.pop()
        } else if (clickIndex === lastIndex + 1 && slots[lastIndex].end === slot.start
                   && current.length < root.maxSelectedSlots) {
            // 仅允许时间首尾相接的相邻槽位，防止午休等停开段被误连选。
            current.push(slot.start)
        } else {
            current = [slot.start]
        }
        root.selectedSlots = current
    }

    function requestReservation() {
        if (root.selectedSlots.length === 0 || root.currentDay === null)
            return
        var slots = root.currentDay.slots
        var first = null
        var last = null
        for (var i = 0; i < slots.length; ++i) {
            if (slots[i].start === root.selectedSlots[0])
                first = slots[i]
            if (slots[i].start === root.selectedSlots[root.selectedSlots.length - 1])
                last = slots[i]
        }
        if (first === null || last === null)
            return
        reservationViewModel.prepareDraft(
                    root.detail.id, root.detail.equipment_code, root.detail.equipment_name,
                    root.detail.lab ? root.detail.lab.lab_name : "",
                    root.currentDay.date, first.start, last.end)
        root.createReservationRequested()
    }

    function durationLabel(count) {
        var minutes = count * 30
        return Math.floor(minutes / 60) + " 小时" + (minutes % 60 > 0 ? " " + (minutes % 60) + " 分钟" : "")
    }

    title: detail.equipment_name ? detail.equipment_name : "设备详情"
    subtitle: detail.equipment_code
              ? ("编号：" + detail.equipment_code + " · " + (detail.lab ? detail.lab.lab_name : ""))
              : "设备基础资料与未来 14 天可预约时段"

    function weekdayName(wd) {
        var names = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        return (wd >= 1 && wd <= 7) ? names[wd] : ""
    }

    function statusLabel(status) {
        switch (status) {
        case "idle": return "空闲"
        case "reserved": return "已预约"
        case "in_use": return "使用中"
        case "maintenance": return "维护中"
        case "disabled": return "已停用"
        default: return status || "未知"
        }
    }

    function statusTone(status) {
        switch (status) {
        case "idle": return "success"
        case "reserved": return "primary"
        case "in_use": return "warning"
        case "maintenance": return "danger"
        case "disabled": return "neutral"
        default: return "neutral"
        }
    }

    function slotStateLabel(state) {
        switch (state) {
        case "available": return "可预约"
        case "occupied": return "已占用"
        case "suspended": return "暂停"
        case "past": return "已过期"
        case "out_of_window": return "窗口外"
        default: return state || ""
        }
    }

    function slotBg(state) {
        switch (state) {
        case "available": return Theme.tint(Theme.successForeground, 0.12)
        case "occupied": return Theme.tint(Theme.primary, 0.12)
        case "suspended": return Theme.tint(Theme.dangerForeground, 0.10)
        default: return Theme.surfaceSunken
        }
    }

    function slotFg(state) {
        switch (state) {
        case "available": return Theme.successForeground
        case "occupied": return Theme.primary
        case "suspended": return Theme.dangerForeground
        default: return Theme.textFaint
        }
    }

    function loadAll() {
        if (root.equipmentId <= 0)
            return
        root.loadedEquipmentId = root.equipmentId
        root.selectedDayIndex = 0
        equipmentViewModel.loadEquipmentDetail(root.equipmentId)
        equipmentViewModel.loadEquipmentSlots(root.equipmentId, "", 14)
    }

    onEquipmentIdChanged: {
        if (root.equipmentId > 0 && root.equipmentId !== root.loadedEquipmentId)
            loadAll()
    }
    Component.onCompleted: {
        if (root.equipmentId > 0 && root.equipmentId !== root.loadedEquipmentId)
            loadAll()
    }

    actions: [
        AppButton {
            variant: "outlined"
            compact: true
            text: "返回设备列表"
            onClicked: root.backRequested()
        },
        AppButton {
            variant: "tonal"
            compact: true
            text: (equipmentViewModel.loadingDetail || equipmentViewModel.loadingSlots) ? "刷新中..." : "刷新"
            onClicked: root.loadAll()
        }
    ]

    InfoBanner {
        Layout.fillWidth: true
        visible: equipmentViewModel.message.length > 0
        message: equipmentViewModel.message
        error: equipmentViewModel.error
        onClosed: equipmentViewModel.clearMessage()
    }

    Flickable {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: mainColumn.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollIndicator.vertical: ScrollIndicator {}

        ColumnLayout {
            id: mainColumn
            width: parent.width
            spacing: 14

            SectionCard {
                Layout.fillWidth: true
                title: "设备档案"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    visible: root.detail.id !== undefined

                    StatusChip {
                        text: root.statusLabel(root.detail.display_status)
                        tone: root.statusTone(root.detail.display_status)
                    }
                    StatusChip {
                        text: root.detail.reservable ? "开放预约" : "当前不可预约"
                        tone: root.detail.reservable ? "success" : "danger"
                    }
                    Label {
                        visible: Boolean(!root.detail.reservable && root.detail.suspend_reason)
                        text: root.detail.suspend_reason === "overdue"
                              ? "该设备存在逾期未还记录，需管理员确认归还后恢复预约"
                              : "该设备处于维护或待核验状态，暂不支持新预约"
                        textFormat: Text.PlainText
                        color: Theme.dangerForeground
                        font.pixelSize: 12
                    }
                    Item { Layout.fillWidth: true }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: 24
                    rowSpacing: 8

                    Label { text: "设备编号：" + (root.detail.equipment_code || "-"); textFormat: Text.PlainText; color: Theme.textSecondary; font.pixelSize: 13 }
                    Label { text: "设备型号：" + (root.detail.model || "-"); textFormat: Text.PlainText; color: Theme.textSecondary; font.pixelSize: 13 }
                    Label { text: "所属实验室：" + (root.detail.lab ? root.detail.lab.lab_name : "-"); textFormat: Text.PlainText; color: Theme.textSecondary; font.pixelSize: 13 }
                    Label { text: "设备分类：" + (root.detail.category_name || "-"); textFormat: Text.PlainText; color: Theme.textSecondary; font.pixelSize: 13 }
                }

                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "规格参数：" + (root.detail.specifications || "暂无说明")
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.pixelSize: 13
                }
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "使用说明：" + (root.detail.usage_note || "暂无说明")
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.pixelSize: 13
                }
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "安全须知：" + (root.detail.safety_note || "请遵守实验室安全规范")
                    textFormat: Text.PlainText
                    color: Theme.warningForeground
                    font.pixelSize: 13
                }
            }

            SectionCard {
                Layout.fillWidth: true
                title: "未来 14 天可预约时段"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Label {
                        text: "时区：" + (equipmentViewModel.slotsData.time_zone || "Asia/Shanghai")
                        textFormat: Text.PlainText
                        color: Theme.textMuted
                        font.pixelSize: 12
                    }
                    Item { Layout.fillWidth: true }
                    StatusChip { text: "可预约"; tone: "success" }
                    StatusChip { text: "已占用"; tone: "primary" }
                    StatusChip { text: "暂停"; tone: "danger" }
                    StatusChip { text: "过期/窗口外"; tone: "neutral" }
                }

                Flickable {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 62
                    clip: true
                    contentWidth: dayTabsRow.implicitWidth
                    contentHeight: height
                    boundsBehavior: Flickable.StopAtBounds

                    Row {
                        id: dayTabsRow
                        spacing: 8

                        Repeater {
                            model: root.slotDays
                            delegate: Rectangle {
                                id: dayTab
                                required property var modelData
                                required property int index
                                readonly property bool selected: root.selectedDayIndex === index

                                width: 92
                                height: 54
                                radius: Theme.radius
                                color: selected ? Theme.primary : Theme.surfaceSunken
                                border.color: selected ? Theme.primary : Theme.surfaceBorder

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.selectedDayIndex = dayTab.index
                                }

                                ColumnLayout {
                                    anchors.centerIn: parent
                                    spacing: 2
                                    Label {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: (dayTab.modelData.date || "").slice(5)
                                        textFormat: Text.PlainText
                                        color: dayTab.selected ? "white" : Theme.textPrimary
                                        font.pixelSize: 13
                                        font.bold: true
                                    }
                                    Label {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: root.weekdayName(dayTab.modelData.weekday) + (dayTab.modelData.open ? "" : " · 闭馆")
                                        textFormat: Text.PlainText
                                        color: dayTab.selected ? Qt.rgba(1, 1, 1, 0.85) : Theme.textMuted
                                        font.pixelSize: 11
                                    }
                                }
                            }
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    visible: root.currentDay !== null && !root.currentDay.open
                    text: "当日实验室闭馆，无可预约时段。"
                    textFormat: Text.PlainText
                    color: Theme.textMuted
                    font.pixelSize: 13
                    padding: 12
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    visible: root.currentDay !== null && root.currentDay.open

                    Repeater {
                        model: root.currentDay ? root.currentDay.slots : []
                        delegate: Rectangle {
                            id: slotCell
                            required property var modelData
                            readonly property bool selected: modelData.state === "available"
                                                             && root.selectedSlots.indexOf(modelData.start) >= 0
                            width: 132
                            height: 46
                            radius: Theme.radius
                            color: slotCell.selected ? Theme.primary : root.slotBg(slotCell.modelData.state)
                            border.color: slotCell.selected ? Theme.primaryPressed : Theme.surfaceBorder
                            border.width: slotCell.selected ? 2 : 1

                            MouseArea {
                                anchors.fill: parent
                                enabled: slotCell.modelData.state === "available"
                                cursorShape: slotCell.modelData.state === "available"
                                             ? Qt.PointingHandCursor : Qt.ForbiddenCursor
                                onClicked: root.toggleSlot(slotCell.modelData)
                            }

                            ColumnLayout {
                                anchors.centerIn: parent
                                spacing: 1
                                Label {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: (slotCell.modelData.start || "") + " - " + (slotCell.modelData.end || "")
                                    textFormat: Text.PlainText
                                    color: slotCell.selected ? "white" : root.slotFg(slotCell.modelData.state)
                                    font.pixelSize: 12
                                    font.bold: true
                                }
                                Label {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: slotCell.selected ? "已选择"
                                          : root.slotStateLabel(slotCell.modelData.state)
                                    textFormat: Text.PlainText
                                    color: slotCell.selected ? Qt.rgba(1, 1, 1, 0.85)
                                                             : root.slotFg(slotCell.modelData.state)
                                    font.pixelSize: 10
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    visible: root.selectedSlots.length > 0

                    Label {
                        text: "已选 " + root.selectedSlots.length + " 格 · 共 "
                              + root.durationLabel(root.selectedSlots.length)
                              + (root.selectedSlots.length >= root.maxSelectedSlots ? "（单次上限 8 小时）" : "")
                        textFormat: Text.PlainText
                        color: Theme.textSecondary
                        font.pixelSize: 13
                        font.bold: true
                    }
                    Item { Layout.fillWidth: true }
                    AppButton {
                        variant: "text"
                        compact: true
                        text: "清除选择"
                        onClicked: root.selectedSlots = []
                    }
                    AppButton {
                        objectName: "applyReservationButton"
                        variant: "filled"
                        text: "申请预约"
                        onClicked: root.requestReservation()
                    }
                }
            }
        }
    }
}
