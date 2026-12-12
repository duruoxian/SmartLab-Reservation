import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 通用确认对话框：420 宽、10 圆角、无边框无阴影，危险操作只把确认按钮变红。
// 确认时先发出 confirmed() 再 accept()，避免 onClosed 清空输入导致取值时序问题。
Dialog {
    id: dialog

    property string message: ""
    property string confirmText: "确认"
    property bool danger: false
    property bool inputVisible: false
    property bool inputRequired: false
    property int inputMaxLength: 200
    property alias inputText: inputField.text
    property string inputPlaceholder: ""
    signal confirmed()

    title: "确认操作"
    anchors.centerIn: parent
    width: Theme.dialogWidth
    modal: true
    padding: 0
    // 标题由 contentItem 自绘：显式清空 Material 默认 header/footer 并去掉顶部留白。
    header: null
    footer: null
    topPadding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    Overlay.modal: Rectangle { color: Theme.scrim }

    background: Rectangle {
        radius: Theme.radiusXl
        color: Theme.surface
    }

    contentItem: ColumnLayout {
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: 24
            Layout.bottomMargin: 20
            spacing: 8

            Label {
                Layout.fillWidth: true
                text: dialog.title
                textFormat: Text.PlainText
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSection
                font.bold: true
            }

            Label {
                Layout.fillWidth: true
                visible: dialog.message.length > 0
                text: dialog.message
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                lineHeight: Theme.lineHeightBody
            }

            AppTextField {
                id: inputField
                objectName: "confirmInput"
                Layout.fillWidth: true
                Layout.topMargin: dialog.inputVisible ? 8 : 0
                visible: dialog.inputVisible
                maximumLength: dialog.inputMaxLength
                placeholderText: dialog.inputPlaceholder
            }
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.margins: 24
            spacing: 8

            AppButton {
                variant: "secondary"
                text: "取消"
                onClicked: dialog.reject()
            }

            AppButton {
                variant: dialog.danger ? "dangerSolid" : "primary"
                text: dialog.confirmText
                enabled: !dialog.inputRequired || inputField.text.trim().length > 0
                onClicked: {
                    dialog.confirmed()
                    dialog.accept()
                }
            }
        }
    }
}
