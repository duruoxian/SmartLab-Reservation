import QtQuick
import QtQuick.Controls
import SmartLab.ui

// 统一输入框：36 高自绘边框 + 叠加式占位文字。
// 原生 Material placeholderText 必须保持为空，避免浮动占位字与边框重叠。
// 外层用 FocusScope 承载 Tab 焦点，内部 TextField 固定为焦点项。
FocusScope {
    id: root

    property string placeholderText: ""
    property alias text: input.text
    property alias maximumLength: input.maximumLength
    property alias echoMode: input.echoMode
    property alias readOnly: input.readOnly
    property alias leftPadding: input.leftPadding
    property alias rightPadding: input.rightPadding
    property alias horizontalAlignment: input.horizontalAlignment
    readonly property TextField field: input

    signal accepted()

    implicitWidth: 220
    implicitHeight: Theme.controlHeight

    HoverHandler { id: hover }

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusMd
        color: !input.enabled ? Theme.neutralBg
             : root.readOnly ? Theme.surfaceMuted : Theme.surface
        border.color: input.activeFocus ? Theme.primary
                    : hover.hovered ? Theme.borderStrong : Theme.border
        border.width: 1
    }

    TextField {
        id: input
        anchors.fill: parent
        focus: true
        Accessible.name: root.Accessible.name
        placeholderText: ""
        leftPadding: 10
        rightPadding: 10
        topPadding: 0
        bottomPadding: 0
        selectByMouse: true
        color: Theme.textPrimary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        verticalAlignment: TextInput.AlignVCenter
        background: null
        onAccepted: root.accepted()
    }

    Label {
        anchors.left: parent.left
        anchors.leftMargin: input.leftPadding
        anchors.right: parent.right
        anchors.rightMargin: input.rightPadding
        anchors.verticalCenter: parent.verticalCenter
        visible: input.text.length === 0 && input.preeditText.length === 0
        text: root.placeholderText
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: Theme.textDisabled
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
    }
}
