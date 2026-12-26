pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F04 设备详情：≥880px 左右两栏（1280×800 窗口默认双栏），左 320 设备信息、右时段选择。
// 时段选择保持连续首尾相接校验、slotsEquipmentId 过滤与 prepareDraft 参数不变。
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
    readonly property int twoColumnWidth: 880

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
        } else if (lastIndex >= 0 && clickIndex === lastIndex + 1 && slots[lastIndex].end === slot.start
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

    function selectedRangeText() {
        if (root.selectedSlots.length === 0)
            return "未选择时段"
        var slots = root.currentDay ? root.currentDay.slots : []
        var first = null
        var last = null
        for (var i = 0; i < slots.length; ++i) {
            if (slots[i].start === root.selectedSlots[0])
                first = slots[i]
            if (slots[i].start === root.selectedSlots[root.selectedSlots.length - 1])
                last = slots[i]
        }
        if (first === null || last === null)
            return "已选 " + root.selectedSlots.length + " 个时段"
        return "已选 " + first.start + "–" + last.end + " · "
                + root.durationLabel(root.selectedSlots.length)
    }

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
        case "teaching": return "教学限借"
        case "occupied": return "已占用"
        case "suspended": return "暂停接单"
        case "past": return "已过期"
        case "out_of_window": return "超出可预约窗口"
        default: return state || ""
        }
    }

    function slotFg(state) {
        switch (state) {
        case "teaching": return Theme.warningFg
        case "occupied": return Theme.textDisabled
        case "suspended": return Theme.dangerFg
        case "past": return Theme.textDisabled
        case "out_of_window": return Theme.textDisabled
        default: return Theme.textPrimary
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

    component LegendItem: RowLayout {
        id: legend
        property string label: ""
        property color tone: Theme.neutralDot

        spacing: 4

        Rectangle {
            implicitWidth: 6
            implicitHeight: 6
            radius: 3
            color: legend.tone
        }

        Label {
            text: legend.label
            textFormat: Text.PlainText
            color: Theme.textTertiary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontCaption
        }
    }

    title: detail.equipment_name ? detail.equipment_name : "设备详情"
    subtitle: detail.equipment_code
              ? ("编号：" + detail.equipment_code + " · " + (detail.lab ? detail.lab.lab_name : ""))
              : "设备基础资料与未来 14 天可预约时段"

    actions: [
        AppButton {
            variant: "ghost"
            compact: true
            text: "返回设备列表"
            onClicked: root.backRequested()
        },
        AppButton {
            variant: "secondary"
            compact: true
            text: (equipmentViewModel.loadingDetail || equipmentViewModel.loadingSlots) ? "刷新中..." : "刷新"
            onClicked: root.loadAll()
        }
    ]

    InfoBanner {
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
        contentHeight: columnsGrid.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollIndicator.vertical: ScrollIndicator {}

        GridLayout {
            id: columnsGrid
            width: parent.width
            columns: root.width >= root.twoColumnWidth ? 2 : 1
            columnSpacing: 16
            rowSpacing: 16

            SectionCard {
                Layout.fillWidth: columnsGrid.columns === 1
                Layout.preferredWidth: columnsGrid.columns === 2 ? 320 : -1
                Layout.maximumWidth: columnsGrid.columns === 2 ? 320 : Number.POSITIVE_INFINITY
                Layout.alignment: Qt.AlignTop
                title: "设备信息"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    StatusChip {
                        text: root.statusLabel(root.detail.display_status)
                        tone: root.statusTone(root.detail.display_status)
                    }

                    StatusChip {
                        // 详情尚未返回时 detail 为 {}，此时不判定可预约状态。
                        visible: root.detail.id !== undefined
                        text: root.detail.reservable ? "开放预约" : "当前不可预约"
                        tone: root.detail.reservable ? "success" : "danger"
                    }

                    Item { Layout.fillWidth: true }
                }

                Label {
                    Layout.fillWidth: true
                    visible: Boolean(!root.detail.reservable && root.detail.suspend_reason)
                    text: root.detail.suspend_reason === "overdue"
                          ? "该设备存在逾期未还记录，需管理员确认归还后恢复预约"
                          : "该设备处于维护或待核验状态，暂不支持新预约"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.dangerFg
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    DetailRow { label: "设备 ID"; value: String(root.equipmentId) }
                    DetailRow { label: "设备编号"; value: root.detail.equipment_code || "-" }
                    DetailRow { label: "设备型号"; value: root.detail.model || "-" }
                    DetailRow { label: "设备分类"; value: root.detail.category_name || "-" }
                    DetailRow { label: "所属实验室"; value: root.detail.lab ? root.detail.lab.lab_name : "-" }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Label {
                        text: "规格参数"
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }

                    Label {
                        Layout.fillWidth: true
                        text: root.detail.specifications || "暂无说明"
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSmall
                        lineHeight: Theme.lineHeightBody
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Label {
                        text: "使用说明"
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }

                    Label {
                        Layout.fillWidth: true
                        text: root.detail.usage_note || "暂无说明"
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSmall
                        lineHeight: Theme.lineHeightBody
                    }
                }

                InfoBanner {
                    message: "安全须知：" + (root.detail.safety_note || "请遵守实验室安全规范")
                    tone: "warning"
                    closable: false
                }
            }

            SectionCard {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                title: "选择预约时段"

                headerActions: [
                    Label {
                        text: "时区：" + (equipmentViewModel.slotsData.time_zone || "Asia/Shanghai")
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    },
                    LegendItem { label: "可预约"; tone: Theme.successDot },
                    LegendItem { label: "已占用"; tone: Theme.neutralDot },
                    LegendItem { label: "暂停"; tone: Theme.dangerDot },
                    LegendItem { label: "不可约"; tone: Theme.textDisabled }
                ]

                Flickable {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 52
                    clip: true
                    contentWidth: dayRow.implicitWidth
                    contentHeight: height
                    boundsBehavior: Flickable.StopAtBounds

                    Row {
                        id: dayRow
                        spacing: 8

                        Repeater {
                            model: root.slotDays

                            delegate: Rectangle {
                                id: dayTab

                                required property var modelData
                                required property int index

                                readonly property bool selected: root.selectedDayIndex === index

                                width: 64
                                height: 52
                                radius: Theme.radiusMd
                                color: dayTab.selected ? Theme.primarySoft : Theme.surface
                                border.color: dayTab.selected ? Theme.primary : Theme.border
                                border.width: 1

                                ColumnLayout {
                                    anchors.centerIn: parent
                                    spacing: 2

                                    Label {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: (dayTab.modelData.date || "").slice(5)
                                        textFormat: Text.PlainText
                                        color: dayTab.selected ? Theme.primary : Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontSmall
                                        font.bold: dayTab.selected
                                    }

                                    Label {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: root.weekdayName(dayTab.modelData.weekday)
                                              + (dayTab.modelData.open ? "" : " · 闭馆")
                                        textFormat: Text.PlainText
                                        color: dayTab.selected ? Theme.primary : Theme.textTertiary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontMicro
                                    }
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.selectedDayIndex = dayTab.index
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
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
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

                            readonly property bool available: modelData.state === "available"
                            readonly property bool selected: slotCell.available
                                                              && root.selectedSlots.indexOf(modelData.start) >= 0
                            readonly property bool occupied: modelData.state === "occupied"
                            readonly property bool suspended: modelData.state === "suspended" || modelData.state === "teaching"

                            width: 104
                            height: 36
                            radius: Theme.radiusMd
                            color: slotCell.selected ? Theme.primary
                                 : slotCell.occupied ? Theme.neutralBg
                                 : slotCell.suspended ? Theme.dangerBg
                                 : Theme.transparent
                            border.color: slotCell.selected ? Theme.primary
                                        : slotCell.available
                                          ? (slotHover.hovered ? Theme.primary : Theme.borderStrong)
                                          : Theme.transparent
                            border.width: 1

                            HoverHandler {
                                id: slotHover
                                cursorShape: slotCell.available ? Qt.PointingHandCursor : Qt.ForbiddenCursor
                            }

                            MouseArea {
                                anchors.fill: parent
                                enabled: slotCell.available
                                onClicked: root.toggleSlot(slotCell.modelData)
                            }

                            Label {
                                anchors.centerIn: parent
                                text: (slotCell.modelData.start || "") + "–" + (slotCell.modelData.end || "")
                                textFormat: Text.PlainText
                                color: slotCell.selected ? Theme.textOnPrimary : root.slotFg(slotCell.modelData.state)
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                                font.strikeout: slotCell.occupied
                            }

                            ToolTip.visible: slotHover.hovered && !slotCell.available
                            ToolTip.delay: 300
                            ToolTip.text: root.slotStateLabel(slotCell.modelData.state)
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: Theme.divider
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Label {
                        Layout.fillWidth: true
                        text: root.selectedRangeText()
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSmall
                    }

                    AppButton {
                        variant: "ghost"
                        compact: true
                        text: "清除"
                        enabled: root.selectedSlots.length > 0
                        onClicked: root.selectedSlots = []
                    }

                    AppButton {
                        objectName: "applyReservationButton"
                        variant: "primary"
                        text: "申请预约"
                        enabled: root.selectedSlots.length > 0
                        onClicked: root.requestReservation()
                    }
                }
            }
        }
    }
}
