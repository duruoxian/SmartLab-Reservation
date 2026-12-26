import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F05 预约申请：单列 640 宽单卡三段式（设备 / 时间 / 用途）。
// 由 F04 选定连续时段后进入；保留草稿、冲突刷新、200 字截断与提交后清空用途。
PageShell {
    id: root

    signal backRequested()
    signal submitSucceeded()

    readonly property var draft: reservationViewModel.draft || {}
    readonly property int equipmentId: draft.equipment_id || 0
    readonly property bool hasDraft: root.equipmentId > 0
    // 时段数据仅确属当前设备时可用，避免串台。
    readonly property bool slotsReady: equipmentViewModel.slotsEquipmentId === root.equipmentId
    readonly property var slotDays: root.slotsReady ? (equipmentViewModel.slotDays || []) : []
    readonly property var currentDay: (selectedDayIndex >= 0 && selectedDayIndex < slotDays.length)
                                      ? slotDays[selectedDayIndex] : null
    readonly property var daySlots: currentDay ? currentDay.slots : []
    readonly property var startOptions: {
        var options = []
        for (var i = 0; i < daySlots.length; ++i)
            if (daySlots[i].state === "available")
                options.push(daySlots[i].start)
        return options
    }
    readonly property var endOptions: buildEndOptions(root.startTime)
    readonly property int maxSlots: 16

    property int selectedDayIndex: 0
    property string startTime: ""
    property string endTime: ""
    property string purpose: ""

    function weekdayName(wd) {
        var names = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        return (wd >= 1 && wd <= 7) ? names[wd] : ""
    }

    // 从 startTime 起向后的连续可用槽位终点（最多 16 格 / 8 小时）。
    function buildEndOptions(fromTime) {
        var options = []
        var previous = fromTime
        var count = 0
        for (var i = 0; i < daySlots.length && count < maxSlots; ++i) {
            if (daySlots[i].start !== previous)
                break
            if (daySlots[i].state !== "available")
                break
            options.push(daySlots[i].end)
            previous = daySlots[i].end
            ++count
        }
        return options
    }

    function durationLabel() {
        var count = root.endOptions.indexOf(root.endTime)
        if (count < 0)
            return root.startTime.length > 0 ? "请选择结束时间" : "请选择起止时间"
        var minutes = (count + 1) * 30
        return Math.floor(minutes / 60) + " 小时"
                + (minutes % 60 > 0 ? " " + (minutes % 60) + " 分钟" : "")
    }

    function syncTimeCombos() {
        startCombo.currentIndex = root.startOptions.indexOf(root.startTime)
        endCombo.currentIndex = root.endOptions.indexOf(root.endTime)
    }

    function applyDay(index) {
        root.selectedDayIndex = index
        bookingDate.text = root.currentDay?.date || ""
        var day = root.currentDay
        if (day === null) {
            root.startTime = ""
            root.endTime = ""
            return
        }
        var available = []
        for (var i = 0; i < day.slots.length; ++i)
            if (day.slots[i].state === "available")
                available.push(day.slots[i])
        root.startTime = available.length > 0 ? available[0].start : ""
        root.endTime = root.endOptions.length > 0 ? root.endOptions[0] : ""
        syncTimeCombos()
    }

    function applyTypedDate(date) {
        const index = slotDays.findIndex(day => day.date === date)
        if (index < 0)
            return false
        if (index !== selectedDayIndex) {
            applyDay(index)
            syncDraft()
        }
        return true
    }

    function syncDraft() {
        if (!hasDraft || !currentDay || root.startTime.length === 0 || root.endTime.length === 0)
            return
        reservationViewModel.prepareDraft(
                    equipmentId, draft.equipment_code, draft.equipment_name,
                    draft.lab_name, currentDay.date, root.startTime, root.endTime)
    }

    function initFromDraft() {
        if (!hasDraft || slotDays.length === 0)
            return
        var date = draft.date || ""
        var index = 0
        for (var i = 0; i < slotDays.length; ++i) {
            if (slotDays[i].date === date) {
                index = i
                break
            }
        }
        root.selectedDayIndex = index
        applyDay(index)
        // 草稿带来的起止时间仍可用时优先沿用。
        if (root.startOptions.indexOf(draft.start_time) >= 0) {
            root.startTime = draft.start_time
            if (root.endOptions.indexOf(draft.end_time) >= 0)
                root.endTime = draft.end_time
            syncTimeCombos()
        }
    }

    onSlotDaysChanged: {
        if (root.hasDraft)
            initFromDraft()
    }

    Component.onCompleted: {
        purposeInput.text = root.purpose
        if (root.hasDraft)
            initFromDraft()
    }

    title: "预约申请"
    subtitle: root.hasDraft
              ? (draft.equipment_name + "（" + draft.equipment_code + "）· "
                 + (draft.lab_name || "") + " · 时长 30 分钟～8 小时")
              : "从设备详情选择可用时段后进入"

    actions: [
        AppButton {
            variant: "ghost"
            compact: true
            text: "返回设备详情"
            onClicked: root.backRequested()
        }
    ]

    InfoBanner {
        visible: reservationViewModel.message.length > 0
        message: reservationViewModel.message
        error: reservationViewModel.error
        onClosed: reservationViewModel.clearMessage()
    }

    // 冲突：保留用途，刷新时段数据后重新选择；成功：清空草稿并跳转 F06。
    Connections {
        target: reservationViewModel
        function onConflictOccurred(reason) {
            if (root.hasDraft)
                equipmentViewModel.loadEquipmentSlots(root.equipmentId, "", 14)
        }
        function onSubmitted(reservation) {
            root.purpose = ""
            purposeInput.text = ""
            root.submitSucceeded()
        }
    }

    EmptyState {
        visible: !root.hasDraft
        title: "尚未选择时段"
        description: "请先在设备详情页选择日期与连续可用时段，再进入本页提交申请。"
        note: "单次预约时长 30 分钟～8 小时；距开始 2 小时以上可自助取消。"
        actionText: "返回设备详情"
        onActionTriggered: root.backRequested()
    }

    // 960×640 最小窗口下表单高于可视区，整卡置于 Flickable 保证提交按钮可滚动到位。
    Flickable {
        id: formScroller
        visible: root.hasDraft
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: formCard.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollIndicator.vertical: ScrollIndicator {}

        SectionCard {
            id: formCard
            width: Math.min(formScroller.width, 640)
            x: Math.max(0, (formScroller.width - width) / 2)

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 10

                Label {
                    text: "设备信息"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                    font.bold: true
                }

                DetailRow { label: "设备"; value: root.draft.equipment_name || "-" }
                DetailRow { label: "编号"; value: root.draft.equipment_code || "-" }
                DetailRow { label: "实验室"; value: root.draft.lab_name || "-" }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.topMargin: 4
                Layout.bottomMargin: 4
                Layout.preferredHeight: 1
                color: Theme.divider
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 10

                Label {
                    text: "时间"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                    font.bold: true
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6

                    Label {
                        text: "预约日期"
                        textFormat: Text.PlainText
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSmall
                    }

                    DateInput {
                        id: bookingDate
                        objectName: "bookingDate"
                        Layout.fillWidth: true
                        label: "预约日期"
                        optional: false
                        enabled: root.slotDays.length > 0
                        earliest: root.slotDays[0]?.date || ""
                        latest: root.slotDays[root.slotDays.length - 1]?.date || ""
                        onPicked: date => root.applyTypedDate(date)
                        onAccepted: root.applyTypedDate(text)
                    }
                    Label {
                        visible: bookingDate.enabled
                        text: bookingDate.valid
                            ? (root.currentDay?.date === bookingDate.text && !root.currentDay.open
                               ? "该日实验室关闭" : "输入后按 Enter 应用")
                            : "请在设备的 14 天可预约窗口内选择日期"
                        color: bookingDate.valid ? Theme.textTertiary : Theme.dangerFg
                        font.pixelSize: Theme.fontCaption
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: 16

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "开始时间"
                            textFormat: Text.PlainText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSmall
                        }

                        AppComboBox {
                            id: startCombo
                            objectName: "startCombo"
                            Layout.fillWidth: true
                            model: root.startOptions
                            enabled: root.startOptions.length > 0
                            Accessible.name: "开始时间"
                            displayText: root.startTime.length > 0 ? root.startTime
                                         : (enabled ? "请选择" : "当日无可约时段")
                            onActivated: function (index) {
                                root.startTime = root.startOptions[index] || ""
                                if (root.endOptions.indexOf(root.endTime) < 0)
                                    root.endTime = root.endOptions.length > 0 ? root.endOptions[0] : ""
                                syncTimeCombos()
                                syncDraft()
                            }
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "结束时间"
                            textFormat: Text.PlainText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSmall
                        }

                        AppComboBox {
                            id: endCombo
                            objectName: "endCombo"
                            Layout.fillWidth: true
                            model: root.endOptions
                            enabled: root.startTime.length > 0
                            Accessible.name: "结束时间"
                            displayText: root.endTime.length > 0 ? root.endTime
                                         : (enabled ? "请选择" : "请先选择开始时间")
                            onActivated: function (index) {
                                root.endTime = root.endOptions[index] || ""
                                syncDraft()
                            }
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    text: "时长：" + root.durationLabel()
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }

                Label {
                    Layout.fillWidth: true
                    visible: daySlots.length > 0 && root.startOptions.length === 0
                    text: "当日可选时段均已被占用或不可预约，请更换日期。"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.dangerFg
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.topMargin: 4
                Layout.bottomMargin: 4
                Layout.preferredHeight: 1
                color: Theme.divider
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8

                Label {
                    text: "用途"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                    font.bold: true
                }

                AppTextArea {
                    id: purposeInput
                    objectName: "purposeInput"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 120
                    maxLength: 200
                    placeholderText: "请简述实验或使用用途（1～200 字，提交后不可修改）"
                    onTextChanged: root.purpose = text
                }

                RowLayout {
                    Layout.fillWidth: true

                    Label {
                        Layout.fillWidth: true
                        text: "提交后进入待审批状态；三个有效预约达上限后不可再申请。"
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }

                    Label {
                        text: root.purpose.length + " / 200"
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }
                }

                AppButton {
                    objectName: "submitReservationButton"
                    Layout.alignment: Qt.AlignRight
                    Layout.topMargin: 4
                    variant: "primary"
                    text: reservationViewModel.submitting ? "提交中..." : "提交预约申请"
                    enabled: bookingDate.text === root.currentDay?.date && !reservationViewModel.submitting && root.purpose.trim().length > 0
                             && root.startTime.length > 0 && root.endTime.length > 0
                    onClicked: reservationViewModel.submitReservation(root.purpose)
                }
            }
        }
    }
}
