pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

RowLayout {
    id: control
    property alias text: edit.text
    property string label: "日期"
    property string placeholderText: "YYYY-MM-DD"
    property string earliest: ""
    property string latest: ""
    property bool optional: true
    readonly property bool valid: (optional && text.trim() === "") || accepts(text.trim())
    signal accepted()
    signal picked(string date)
    spacing: 4

    function parse(value) {
        const parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
        if (!parts || Number(parts[1]) < 1900 || Number(parts[1]) > 2199)
            return null
        const date = new Date(Number(parts[1]), Number(parts[2]) - 1, Number(parts[3]), 12)
        return Qt.formatDate(date, "yyyy-MM-dd") === value ? date : null
    }

    function accepts(value) {
        return parse(value) !== null && (!earliest || value >= earliest) && (!latest || value <= latest)
    }

    function openCalendar() {
        if (calendar.opened) {
            calendar.close()
            return
        }
        let date = parse(text.trim()) || new Date()
        const iso = Qt.formatDate(date, "yyyy-MM-dd")
        if (earliest && iso < earliest)
            date = parse(earliest) || date
        if (latest && iso > latest)
            date = parse(latest) || date
        calendar.setMonth(date.getFullYear(), date.getMonth())
        const overlay = Overlay.overlay
        if (!overlay)
            return
        const position = control.mapToItem(overlay, 0, 0)
        calendar.x = Math.max(8, Math.min(position.x, overlay.width - calendar.width - 8))
        calendar.y = position.y + control.height + calendar.implicitHeight + 12 <= overlay.height
                ? position.y + control.height + 4
                : Math.max(8, position.y - calendar.implicitHeight - 4)
        calendar.open()
    }

    AppTextField {
        id: edit
        Layout.fillWidth: true
        Layout.minimumWidth: 70
        placeholderText: control.placeholderText
        Accessible.name: control.label
        maximumLength: 10
        onAccepted: control.accepted()
    }
    AppButton {
        Layout.preferredWidth: 36
        Layout.preferredHeight: Theme.controlHeight
        compact: true
        variant: "secondary"
        text: "▦"
        Accessible.name: "选择" + control.label
        ToolTip.visible: hovered
        ToolTip.text: Accessible.name
        onClicked: control.openCalendar()
    }

    Popup {
        id: calendar
        parent: Overlay.overlay
        width: 306
        padding: 12
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        property int year: 2000
        property int month: 0
        readonly property date first: new Date(year, month, 1, 12)
        readonly property int leading: (first.getDay() + 6) % 7
        readonly property int days: new Date(year, month + 1, 0, 12).getDate()
        readonly property string today: Qt.formatDate(new Date(), "yyyy-MM-dd")

        function setMonth(year, month) {
            const date = new Date(year, month, 1, 12)
            calendar.year = date.getFullYear()
            calendar.month = date.getMonth()
        }

        background: Rectangle {
            radius: Theme.radiusLg
            color: Theme.surface
            border.color: Theme.borderStrong
        }

        contentItem: ColumnLayout {
            spacing: 5
            RowLayout {
                Layout.fillWidth: true
                AppButton {
                    variant: "ghost"
                    compact: true
                    text: "‹"
                    Accessible.name: "上个月"
                    enabled: calendar.year > 1900 || calendar.month > 0
                    onClicked: calendar.setMonth(calendar.year, calendar.month - 1)
                }
                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    font.bold: true
                    color: Theme.textPrimary
                    text: calendar.year + " 年 " + (calendar.month + 1) + " 月"
                }
                AppButton {
                    variant: "ghost"
                    compact: true
                    text: "›"
                    Accessible.name: "下个月"
                    enabled: calendar.year < 2199 || calendar.month < 11
                    onClicked: calendar.setMonth(calendar.year, calendar.month + 1)
                }
            }
            GridLayout {
                Layout.fillWidth: true
                columns: 7
                rowSpacing: 2
                columnSpacing: 2
                Repeater {
                    model: ["一", "二", "三", "四", "五", "六", "日"]
                    Label {
                        required property string modelData
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: modelData
                        color: Theme.textTertiary
                        font.pixelSize: Theme.fontCaption
                    }
                }
                Repeater {
                    model: 42
                    delegate: Button {
                        id: cell
                        required property int index
                        readonly property int day: index - calendar.leading + 1
                        readonly property bool inMonth: day >= 1 && day <= calendar.days
                        readonly property string iso: inMonth
                             ? Qt.formatDate(new Date(calendar.year, calendar.month, day, 12), "yyyy-MM-dd") : ""
                        readonly property bool selected: iso !== "" && iso === control.text.trim()
                        Layout.fillWidth: true
                        Layout.preferredWidth: 35
                        Layout.preferredHeight: 31
                        enabled: inMonth && control.accepts(iso)
                        text: inMonth ? String(day) : ""
                        Accessible.name: iso
                        padding: 0
                        focusPolicy: Qt.StrongFocus
                        background: Rectangle {
                            radius: Theme.radiusSm
                            color: cell.selected ? Theme.primary
                                : cell.hovered && cell.enabled ? Theme.primarySoft : Theme.transparent
                            border.color: cell.iso === calendar.today || cell.visualFocus
                                ? Theme.primaryBorder : Theme.transparent
                        }
                        contentItem: Label {
                            text: cell.text
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            color: cell.selected ? Theme.textOnPrimary
                                : cell.enabled ? Theme.textPrimary : Theme.textDisabled
                        }
                        onClicked: {
                            control.text = iso
                            calendar.close()
                            control.picked(iso)
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                AppButton {
                    compact: true
                    variant: "ghost"
                    text: "今天"
                    enabled: control.accepts(calendar.today)
                    onClicked: {
                        control.text = calendar.today
                        calendar.close()
                        control.picked(control.text)
                    }
                }
                AppButton {
                    compact: true
                    variant: "ghost"
                    text: "清空"
                    visible: control.optional
                    onClicked: {
                        control.text = ""
                        calendar.close()
                        control.picked("")
                    }
                }
            }
        }
    }
}

