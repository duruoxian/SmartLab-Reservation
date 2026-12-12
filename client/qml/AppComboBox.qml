pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import SmartLab.ui

// 统一下拉框：抵消 Material inset，1px 边框仅变色，弹层轻量无勾选标记。
ComboBox {
    id: control

    implicitHeight: Theme.controlHeight
    topInset: 0
    bottomInset: 0
    leftInset: 0
    rightInset: 0
    leftPadding: 10
    rightPadding: 28
    hoverEnabled: true
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontBody

    HoverHandler { cursorShape: Qt.PointingHandCursor }

    delegate: ItemDelegate {
        id: itemDelegate
        required property var modelData
        required property int index
        // 弹层带 4px 内边距，按 ListView 实际宽度对齐，避免右侧 8px 溢出裁剪。
        width: ListView.view ? ListView.view.width : control.width
        implicitHeight: 32
        padding: 0
        hoverEnabled: control.popup.visible
        contentItem: Label {
            leftPadding: 10
            rightPadding: 10
            text: control.textRole ? itemDelegate.modelData[control.textRole] : itemDelegate.modelData
            textFormat: Text.PlainText
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            color: control.currentIndex === itemDelegate.index ? Theme.primary : Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSmall
        }
        background: Rectangle {
            radius: Theme.radiusSm
            color: itemDelegate.hovered ? Theme.surfaceHover
                 : control.currentIndex === itemDelegate.index ? Theme.primarySoft
                 : Theme.transparent
        }
    }

    indicator: Label {
        x: control.width - width - 10
        y: control.topPadding + (control.availableHeight - height) / 2
        text: "▾"
        textFormat: Text.PlainText
        color: Theme.textTertiary
        font.pixelSize: Theme.fontCaption
    }

    contentItem: Label {
        text: control.displayText
        textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
        leftPadding: 0
        rightPadding: 0
        elide: Text.ElideRight
        color: control.enabled ? Theme.textPrimary : Theme.textDisabled
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
    }

    background: Rectangle {
        radius: Theme.radiusMd
        color: control.enabled ? Theme.surface : Theme.neutralBg
        border.color: control.activeFocus || control.popup.visible ? Theme.primary
                    : control.hovered ? Theme.borderStrong : Theme.border
        border.width: 1
    }

    popup: Popup {
        y: control.height + 4
        width: control.width
        padding: 4
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 320)

        background: Rectangle {
            radius: Theme.radiusLg
            color: Theme.surface
            border.color: Theme.border
            border.width: 1
        }

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
    }
}
