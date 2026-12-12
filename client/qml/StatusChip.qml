import QtQuick
import QtQuick.Controls
import SmartLab.ui

// 状态徽标：tone = success / danger / warning / primary / neutral。
// dot 为真时显示 6px 圆点 + 文字（表格状态列），否则为浅底胶囊。
Item {
    id: root

    property string text: ""
    property string tone: "neutral"
    property bool dot: false

    readonly property color toneFg: root.tone === "success" ? Theme.successFg
                                  : root.tone === "danger" ? Theme.dangerFg
                                  : root.tone === "warning" ? Theme.warningFg
                                  : root.tone === "primary" ? Theme.primary
                                  : Theme.neutralFg
    readonly property color toneBg: root.tone === "success" ? Theme.successBg
                                  : root.tone === "danger" ? Theme.dangerBg
                                  : root.tone === "warning" ? Theme.warningBg
                                  : root.tone === "primary" ? Theme.primarySoft
                                  : Theme.neutralBg
    readonly property color toneDot: root.tone === "success" ? Theme.successDot
                                   : root.tone === "danger" ? Theme.dangerDot
                                   : root.tone === "warning" ? Theme.warningDot
                                   : root.tone === "primary" ? Theme.primary
                                   : Theme.neutralDot

    implicitWidth: root.dot ? dotRow.implicitWidth : chipLabel.implicitWidth + 16
    implicitHeight: 22

    Rectangle {
        anchors.fill: parent
        visible: !root.dot
        radius: Theme.radiusSm
        color: root.toneBg
    }

    Row {
        id: dotRow
        visible: root.dot
        anchors.verticalCenter: parent.verticalCenter
        spacing: 6

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 6
            height: 6
            radius: 3
            color: root.toneDot
        }

        Label {
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            textFormat: Text.PlainText
            color: root.toneFg
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontCaption
        }
    }

    Label {
        id: chipLabel
        anchors.centerIn: parent
        visible: !root.dot
        text: root.text
        textFormat: Text.PlainText
        color: root.toneFg
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontCaption
    }
}
