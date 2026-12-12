import QtQuick
import QtQuick.Controls
import SmartLab.ui

// 圆形头像：浅主色底 + 主色首字，尺寸 28 / 32 / 48。
Rectangle {
    id: root

    property string name: ""
    property int size: 32

    width: size
    height: size
    implicitWidth: size
    implicitHeight: size
    radius: size / 2
    color: Theme.primarySoft

    Label {
        anchors.centerIn: parent
        text: root.name.length > 0 ? root.name.charAt(0) : "?"
        textFormat: Text.PlainText
        color: Theme.primary
        font.family: Theme.fontFamily
        font.pixelSize: Math.max(Theme.fontCaption, Math.round(root.size * 0.4))
        font.bold: true
    }
}
