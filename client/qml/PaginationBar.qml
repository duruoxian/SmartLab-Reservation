import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 统一分页条：左侧总数，右侧上一页 / 当前页 / 下一页。
RowLayout {
    id: bar

    property int page: 1
    property bool hasMore: false
    property bool busy: false
    property int total: -1
    signal pageRequested(int page)

    Layout.fillWidth: true
    spacing: 8

    Label {
        visible: bar.total >= 0
        text: "共 " + bar.total + " 条"
        textFormat: Text.PlainText
        color: Theme.textTertiary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontCaption
    }

    Item { Layout.fillWidth: true }

    AppButton {
        variant: "secondary"
        compact: true
        text: "上一页"
        enabled: !bar.busy && bar.page > 1
        onClicked: bar.pageRequested(bar.page - 1)
    }

    Label {
        text: "第 " + bar.page + " 页"
        textFormat: Text.PlainText
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontCaption
    }

    AppButton {
        variant: "secondary"
        compact: true
        text: "下一页"
        enabled: !bar.busy && bar.hasMore
        onClicked: bar.pageRequested(bar.page + 1)
    }
}
