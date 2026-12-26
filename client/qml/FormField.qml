import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 统一表单字段：13px 标签 + AppTextField（内置密码显示切换）+ 可选说明。
ColumnLayout {
    id: root

    property string label: ""
    property string hint: ""
    property string placeholderText: ""
    // 创建时记录一次密码字段身份：显隐按钮据此常驻，不随 echoMode 切换而消失。
    property bool passwordToggle: false
    property alias text: field.text
    property alias maximumLength: field.maximumLength
    property alias echoMode: field.echoMode
    property alias readOnly: field.readOnly
    signal accepted()

    Layout.fillWidth: true
    spacing: 6

    Component.onCompleted: root.passwordToggle = (root.echoMode === TextInput.Password)

    Label {
        text: root.label
        textFormat: Text.PlainText
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontSmall
    }

    AppTextField {
        id: field
        Layout.fillWidth: true
        Accessible.name: root.label
        placeholderText: root.placeholderText
        rightPadding: root.passwordToggle ? 48 : 10
        onAccepted: root.accepted()

        AppButton {
            variant: "ghost"
            compact: true
            visible: root.passwordToggle
            implicitWidth: 46
            implicitHeight: 28
            leftPadding: 4
            rightPadding: 4
            anchors.right: parent.right
            anchors.rightMargin: 4
            anchors.verticalCenter: parent.verticalCenter
            text: field.echoMode === TextInput.Password ? "显示" : "隐藏"
            onClicked: field.echoMode = field.echoMode === TextInput.Password
                                        ? TextInput.Normal : TextInput.Password
        }
    }

    Label {
        Layout.fillWidth: true
        visible: root.hint.length > 0
        text: root.hint
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.textTertiary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontCaption
    }
}
