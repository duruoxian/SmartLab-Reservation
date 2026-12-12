import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 详情行：左侧 88px 标签列，右侧可换行值。
RowLayout {
    id: root

    property string label: ""
    property string value: ""

    spacing: 12

    Label {
        Layout.preferredWidth: 88
        Layout.minimumWidth: 88
        Layout.maximumWidth: 88
        text: root.label
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: Theme.textTertiary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontSmall
    }

    Label {
        Layout.fillWidth: true
        text: root.value
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.textPrimary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        lineHeight: Theme.lineHeightBody
    }
}
