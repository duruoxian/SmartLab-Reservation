import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 白底卡片：1px 边框、8 圆角。flush 时内容区无内边距，列表行直接贴边。
Rectangle {
    id: card

    property string title: ""
    property string subtitle: ""
    property bool flush: false
    property bool clickable: false
    property alias headerActions: headerActionsRow.data
    default property alias content: body.data

    signal clicked()

    implicitWidth: 320
    implicitHeight: layout.implicitHeight
    radius: Theme.radiusLg
    color: Theme.surface
    border.color: Theme.border
    border.width: 1

    MouseArea {
        anchors.fill: parent
        enabled: card.clickable
        hoverEnabled: card.clickable
        cursorShape: Qt.PointingHandCursor
        onClicked: card.clicked()
    }

    ColumnLayout {
        id: layout
        anchors.fill: parent
        spacing: 0

        Item {
            id: header
            Layout.fillWidth: true
            visible: card.title.length > 0 || card.subtitle.length > 0
                     || headerActionsRow.implicitWidth > 0
            implicitHeight: headerRow.implicitHeight + 28

            RowLayout {
                id: headerRow
                anchors.fill: parent
                anchors.leftMargin: 20
                anchors.rightMargin: 20
                anchors.topMargin: 16
                anchors.bottomMargin: 12
                spacing: 12

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Label {
                        text: card.title
                        textFormat: Text.PlainText
                        visible: card.title.length > 0
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSection
                        font.bold: true
                    }

                    Label {
                        Layout.fillWidth: true
                        visible: card.subtitle.length > 0
                        text: card.subtitle
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }
                }

                RowLayout {
                    id: headerActionsRow
                    Layout.alignment: Qt.AlignTop
                    spacing: 8
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            visible: card.flush && header.visible
            color: Theme.divider
        }

        ColumnLayout {
            id: body
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: card.flush ? 0 : 20
            Layout.rightMargin: card.flush ? 0 : 20
            Layout.topMargin: card.flush ? 0 : (header.visible ? 14 : 20)
            Layout.bottomMargin: card.flush ? 0 : 20
            spacing: card.flush ? 0 : 12
        }
    }
}
