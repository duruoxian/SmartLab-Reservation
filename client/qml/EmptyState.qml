import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 空状态：标题 + 说明 + 可选操作。framed 为假时嵌在列表内，不画外框。
Rectangle {
    id: root

    property string title: ""
    property string description: ""
    property string note: ""
    property string actionText: ""
    property bool framed: true

    signal actionTriggered()

    Layout.fillWidth: true
    Layout.fillHeight: true
    implicitHeight: 220
    radius: Theme.radiusLg
    color: root.framed ? Theme.surface : Theme.transparent
    border.color: Theme.border
    border.width: root.framed ? 1 : 0

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 420)
        spacing: 8

        Label {
            Layout.fillWidth: true
            text: root.title
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignHCenter
            color: Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSection
            font.bold: true
        }

        Label {
            Layout.fillWidth: true
            text: root.description
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: Theme.textTertiary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSmall
            lineHeight: Theme.lineHeightBody
        }

        Label {
            Layout.fillWidth: true
            visible: root.note.length > 0
            text: root.note
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: Theme.textDisabled
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontCaption
        }

        AppButton {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 4
            visible: root.actionText.length > 0
            variant: "secondary"
            compact: true
            text: root.actionText
            onClicked: root.actionTriggered()
        }
    }
}
