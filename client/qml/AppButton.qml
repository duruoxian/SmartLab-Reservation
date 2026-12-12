import QtQuick
import QtQuick.Controls
import SmartLab.ui

// 统一按钮：primary / secondary / ghost / danger / dangerSolid。
// 旧名称兼容：filled → primary，tonal / outlined → secondary，text → ghost。
// 四个 inset 归零以抵消 Material 6px 内缩，保证与输入框同高对齐。
Button {
    id: control

    property string variant: "primary"
    property bool compact: false

    readonly property string resolvedVariant: {
        if (variant === "filled")
            return "primary"
        if (variant === "tonal" || variant === "outlined")
            return "secondary"
        if (variant === "text")
            return "ghost"
        return variant
    }

    implicitHeight: compact ? Theme.controlHeightSm : Theme.controlHeight
    implicitWidth: Math.max(contentLabel.implicitWidth + (compact ? 20 : 28), compact ? 56 : 72)
    topInset: 0
    bottomInset: 0
    leftInset: 0
    rightInset: 0
    leftPadding: compact ? 10 : 14
    rightPadding: compact ? 10 : 14
    hoverEnabled: true

    HoverHandler {
        cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
    }

    contentItem: Label {
        id: contentLabel
        text: control.text
        textFormat: Text.PlainText
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        color: {
            if (!control.enabled)
                return Theme.textDisabled
            if (control.resolvedVariant === "primary" || control.resolvedVariant === "dangerSolid")
                return Theme.textOnPrimary
            if (control.resolvedVariant === "danger")
                return Theme.dangerFg
            if (control.resolvedVariant === "ghost")
                return control.down ? Theme.textPrimary : Theme.textSecondary
            return Theme.textPrimary
        }
        font.family: Theme.fontFamily
        font.pixelSize: control.compact ? Theme.fontSmall : Theme.fontBody
    }

    background: Rectangle {
        radius: Theme.radiusMd
        color: {
            if (!control.enabled)
                return Theme.neutralBg
            if (control.resolvedVariant === "primary") {
                if (control.down)
                    return Theme.primaryPressed
                return control.hovered ? Theme.primaryHover : Theme.primary
            }
            if (control.resolvedVariant === "dangerSolid")
                return control.hovered || control.down ? Theme.dangerSolidHover : Theme.dangerSolid
            if (control.resolvedVariant === "secondary") {
                if (control.down)
                    return Theme.surfacePressed
                return control.hovered ? Theme.surfaceMuted : Theme.surface
            }
            if (control.resolvedVariant === "ghost") {
                if (control.down)
                    return Theme.surfacePressed
                return control.hovered ? Theme.surfaceHover : Theme.transparent
            }
            if (control.resolvedVariant === "danger")
                return control.hovered || control.down ? Theme.dangerBg : Theme.surface
            return Theme.transparent
        }
        border.color: {
            if (!control.enabled)
                return Theme.border
            if (control.resolvedVariant === "secondary")
                return Theme.borderStrong
            if (control.resolvedVariant === "danger")
                return Theme.dangerBorder
            return Theme.transparent
        }
        border.width: control.enabled
                      && (control.resolvedVariant === "secondary" || control.resolvedVariant === "danger") ? 1 : 0

        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: Theme.transparent
            visible: control.visualFocus
            border.color: Theme.focusRing
            border.width: 2
        }
    }
}
