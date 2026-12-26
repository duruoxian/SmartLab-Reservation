pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

Dialog {
    id: dialog
    title: editing ? "调整并重新申报" : "申报学期课次"
    width: Math.min(720, parent ? parent.width - 42 : 720)
    anchors.centerIn: parent
    modal: true
    property var assignments: []
    property var labs: []
    property var categories: []
    property var editing: null
    property string errorText: ""
    readonly property var assignment: assignments[assignmentBox.currentIndex] || null
    readonly property var activeLabs: labs.filter(lab => lab.is_active)
    signal submitted(var values, var plan)

    function begin(plan) {
        editing = plan
        errorText = ""
        queue.clear()
        if (plan) {
            for (const row of plan.sessions) {
                const lab = labs.find(item => item.id === row.lab_id)
                const zone = lab?.time_zone || "Asia/Shanghai"
                queue.append({
                    lab_id: row.lab_id, category_code: row.category_code, minimum: row.minimum,
                    start_at: row.start_at, end_at: row.end_at,
                    date: workspaceApi.localDateTime(row.start_at, zone).slice(0, 10),
                    span: workspaceApi.localDateTime(row.start_at, zone).slice(11)
                          + "–" + workspaceApi.localDateTime(row.end_at, zone).slice(11),
                    lab_name: lab?.lab_name || String(row.lab_id)
                })
            }
        }
        assignmentBox.currentIndex = plan ? assignments.findIndex(item => item.id === plan.assignment_id) : 0
        dateInput.text = assignment ? assignment.starts_on : ""
        startTime.text = "14:00"
        endTime.text = "16:00"
        minimum.value = 1
        open()
    }

    function append() {
        const room = activeLabs[labBox.currentIndex]
        const category = categories[categoryBox.currentIndex]
        if (!assignment || !room || !category || !dateInput.valid) {
            errorText = "请选择任课、实验室、设备类型和学期内的日期。"
            return
        }
        const start = workspaceApi.isoDateTime(dateInput.text, startTime.text.trim(), room.time_zone)
        const end = workspaceApi.isoDateTime(dateInput.text, endTime.text.trim(), room.time_zone)
        if (!start || !end || start >= end) {
            errorText = "请输入有效的时段，结束时间须晚于开始时间。"
            return
        }
        for (let i = 0; i < queue.count; ++i) {
            const row = queue.get(i)
            if (start < row.end_at && end > row.start_at) {
                errorText = "该时段与已添加的课次重叠。"
                return
            }
        }
        queue.append({lab_id:room.id, category_code:category.code, minimum:minimum.value,
                      start_at:start, end_at:end, date:dateInput.text, lab_name:room.lab_name,
                      span:startTime.text.trim() + "–" + endTime.text.trim()})
        errorText = ""
    }

    function send() {
        const sessions = []
        for (let i = 0; i < queue.count; ++i) {
            const row = queue.get(i)
            sessions.push({lab_id:row.lab_id, category_code:row.category_code, minimum:row.minimum,
                           start_at:row.start_at, end_at:row.end_at})
        }
        submitted({assignment_id:assignment.id, sessions:sessions}, editing)
    }

    ListModel { id: queue }

    contentItem: ColumnLayout {
        spacing: 10
        Label { text: "任课" }
        ComboBox {
            id: assignmentBox
            Layout.fillWidth: true
            model: dialog.assignments
            textRole: "course"
            enabled: !dialog.editing
            Accessible.name: "任课"
            onActivated: {
                if (!dateInput.valid && dialog.assignment)
                    dateInput.text = dialog.assignment.starts_on
            }
        }
        RowLayout {
            Layout.fillWidth: true
            ComboBox { id: labBox; Layout.fillWidth: true; model: dialog.activeLabs; textRole: "lab_name"; Accessible.name: "实验室" }
            ComboBox { id: categoryBox; Layout.fillWidth: true; model: dialog.categories; textRole: "name"; Accessible.name: "设备类型" }
        }
        RowLayout {
            Layout.fillWidth: true
            DateInput {
                id: dateInput
                Layout.fillWidth: true
                label: "课次日期"
                optional: false
                earliest: dialog.assignment?.starts_on || ""
                latest: dialog.assignment?.ends_on || ""
            }
            AppTextField { id: startTime; Layout.preferredWidth: 73; placeholderText: "开始"; Accessible.name: "开始时间 HH:mm"; maximumLength: 5 }
            AppTextField { id: endTime; Layout.preferredWidth: 73; placeholderText: "结束"; Accessible.name: "结束时间 HH:mm"; maximumLength: 5 }
            Label { text: "最低台数" }
            SpinBox { id: minimum; from: 1; to: 1000; editable: true; Accessible.name: "最低台数" }
            AppButton { text: "添加课次"; enabled: queue.count < 120; onClicked: dialog.append() }
        }
        Label {
            Layout.fillWidth: true
            text: labBox.currentIndex >= 0 ? "时间使用实验室时区 " + (dialog.activeLabs[labBox.currentIndex]?.time_zone || "") : ""
            color: Theme.textTertiary
            font.pixelSize: Theme.fontCaption
        }
        Label {
            Layout.fillWidth: true
            visible: dialog.errorText.length > 0
            text: dialog.errorText
            wrapMode: Text.Wrap
            color: Theme.dangerFg
        }
        ListView {
            id: sessionList
            Layout.fillWidth: true
            Layout.preferredHeight: 160
            clip: true
            model: queue
            ScrollBar.vertical: ScrollBar {}
            delegate: RowLayout {
                id: entry
                required property int index
                required property string date
                required property string span
                required property string lab_name
                required property string category_code
                required property int minimum
                width: sessionList.width - 10
                Label {
                    Layout.fillWidth: true
                    text: entry.date + "  " + entry.span + "  " + entry.lab_name + "  "
                          + (dialog.categories.find(item => item.code === entry.category_code)?.name || entry.category_code)
                          + "  " + entry.minimum + " 台"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                }
                AppButton {
                    compact: true
                    variant: "ghost"
                    text: "移除"
                    onClicked: queue.remove(entry.index)
                }
            }
            Label {
                visible: queue.count === 0
                anchors.centerIn: parent
                text: "添加课次后可在此核对整份计划"
                color: Theme.textTertiary
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            AppButton { text: "取消"; variant: "secondary"; onClicked: dialog.close() }
            AppButton {
                text: "提交 " + queue.count + " 个课次"
                variant: "primary"
                enabled: queue.count > 0 && dialog.assignment !== null
                onClicked: dialog.send()
            }
        }
    }
}

