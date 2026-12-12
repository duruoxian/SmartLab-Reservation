import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 统一页面框架：页头（标题 / 副标题 / 规划徽标 / 操作区）+ 内容区。
ColumnLayout {
    id: shell

    property string title: ""
    property string subtitle: ""
    property string badge: ""
    property alias actions: actionsRow.data
    default property alias content: body.data

    spacing: 20

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4

            Label {
                text: shell.title
                textFormat: Text.PlainText
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontPageTitle
                font.bold: true
            }

            Label {
                Layout.fillWidth: true
                visible: shell.subtitle.length > 0
                text: shell.subtitle
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.textTertiary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSmall
            }
        }

        Rectangle {
            visible: shell.badge.length > 0
            implicitWidth: badgeLabel.implicitWidth + 12
            implicitHeight: 22
            radius: Theme.radiusSm
            color: Theme.neutralBg

            Label {
                id: badgeLabel
                anchors.centerIn: parent
                text: shell.badge
                textFormat: Text.PlainText
                color: Theme.neutralFg
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontCaption
            }
        }

        RowLayout {
            id: actionsRow
            spacing: 8
        }
    }

    ColumnLayout {
        id: body
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 16
    }
}
