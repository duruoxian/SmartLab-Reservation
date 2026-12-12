import QtQuick
import QtQuick.Layouts
import SmartLab.ui

// 列表行：无边框无圆角，最小高 56，底部 1px 分隔线，悬停浅灰底。
Item {
    id: row

    property bool clickable: false
    default property alias content: body.data

    signal clicked()

    implicitWidth: 0
    implicitHeight: Math.max(Theme.rowMinHeight, body.implicitHeight + 24)
    height: implicitHeight

    Rectangle {
        anchors.fill: parent
        color: pointer.containsMouse ? Theme.surfaceMuted : Theme.transparent
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.divider
    }

    MouseArea {
        id: pointer
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: row.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            if (row.clickable)
                row.clicked()
        }
    }

    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        anchors.topMargin: 12
        anchors.bottomMargin: 12
        spacing: 6
    }
}
