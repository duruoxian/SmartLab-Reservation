import QtQuick
import QtQuick.Controls
import SmartLab.ui

// 统一多行输入：自绘边框、占位文字与内容滚动。
// TextArea 没有 maximumLength，超长内容在本组件 onTextChanged 内截断。
Item {
    id: root

    property string placeholderText: ""
    property int maxLength: 0
    property alias text: area.text
    property alias cursorPosition: area.cursorPosition
    property alias readOnly: area.readOnly

    implicitWidth: 320
    implicitHeight: 120

    HoverHandler { id: hover }

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusMd
        color: !area.enabled ? Theme.neutralBg
             : root.readOnly ? Theme.surfaceMuted : Theme.surface
        border.color: area.activeFocus ? Theme.primary
                    : hover.hovered ? Theme.borderStrong : Theme.border
        border.width: 1
    }

    ScrollView {
        id: scroller
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        TextArea {
            id: area
            width: scroller.availableWidth
            height: Math.max(implicitHeight, scroller.availableHeight)
            Accessible.name: root.Accessible.name
            placeholderText: ""
            leftPadding: 10
            rightPadding: 10
            topPadding: 8
            bottomPadding: 8
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            color: Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            background: null
            onTextChanged: {
                if (root.maxLength > 0 && area.length > root.maxLength) {
                    var pos = area.cursorPosition
                    area.text = area.text.slice(0, root.maxLength)
                    area.cursorPosition = Math.min(pos, root.maxLength)
                }
            }
        }
    }

    TapHandler {
        onTapped: area.forceActiveFocus()
    }

    Label {
        anchors.left: parent.left
        anchors.leftMargin: area.leftPadding
        anchors.right: parent.right
        anchors.rightMargin: area.rightPadding
        anchors.top: parent.top
        anchors.topMargin: area.topPadding
        visible: area.text.length === 0 && area.preeditText.length === 0
        text: root.placeholderText
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.textDisabled
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
    }
}
