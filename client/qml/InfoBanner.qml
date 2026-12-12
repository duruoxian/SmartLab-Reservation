import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 业务结果提示条：tone = info / success / warning / danger；error 等同 danger。
// closable 为假时（冻结横幅、安全须知）不显示关闭按钮。
Rectangle {
    id: banner

    property string message: ""
    property bool error: false
    property string tone: "success"
    property bool closable: true
    signal closed()

    readonly property string resolvedTone: banner.error ? "danger" : banner.tone
    readonly property color toneFg: banner.resolvedTone === "danger" ? Theme.dangerFg
                                  : banner.resolvedTone === "warning" ? Theme.warningFg
                                  : banner.resolvedTone === "success" ? Theme.successFg
                                  : Theme.primary
    readonly property color toneBg: banner.resolvedTone === "danger" ? Theme.dangerBg
                                  : banner.resolvedTone === "warning" ? Theme.warningBg
                                  : banner.resolvedTone === "success" ? Theme.successBg
                                  : Theme.primarySoft
    readonly property color toneBorder: banner.resolvedTone === "danger" ? Theme.dangerBorder
                                      : banner.resolvedTone === "warning" ? Theme.warningBorder
                                      : banner.resolvedTone === "success" ? Theme.successBorder
                                      : Theme.primaryBorder

    Layout.fillWidth: true
    implicitHeight: Math.max(40, messageLabel.implicitHeight + 20)
    radius: Theme.radiusMd
    color: banner.toneBg
    border.color: banner.toneBorder
    border.width: 1

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: banner.closable ? 6 : 12
        spacing: 8

        Label {
            id: messageLabel
            Layout.fillWidth: true
            text: banner.message
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: banner.toneFg
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSmall
            lineHeight: Theme.lineHeightBody
        }

        AppButton {
            visible: banner.closable
            variant: "ghost"
            compact: true
            implicitWidth: 26
            implicitHeight: 26
            text: "×"
            onClicked: banner.closed()
        }
    }
}
