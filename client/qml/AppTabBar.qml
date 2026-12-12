pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 下划线式标签栏：标签 14px，选中主色 + 2px 下划线，计数为中性小胶囊。
// 用法与 TabBar 一致：currentIndex / onCurrentIndexChanged 保持不变。
TabBar {
    id: bar

    property var tabs: []
    property var counts: ({})

    implicitHeight: 40
    padding: 0
    spacing: 24

    onTabsChanged: {
        if (tabs.length > 0 && currentIndex < 0)
            currentIndex = 0
    }

    background: Rectangle {
        color: Theme.transparent

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.border
        }
    }

    Repeater {
        model: bar.tabs

        delegate: TabButton {
            id: tab

            required property var modelData
            required property int index

            readonly property bool active: bar.currentIndex === index
            // 计数键可能缺省，用 var 兼容非字符串键，缺失时回退到 tab 自身 key。
            property var countKey: (modelData.countKey !== undefined && modelData.countKey !== null)
                                   ? modelData.countKey : modelData.key
            readonly property bool hasCount: Boolean(tab.countKey)
                                             && Boolean(bar.counts)
                                             && bar.counts[tab.countKey] !== undefined
            readonly property int count: tab.hasCount ? bar.counts[tab.countKey]
                                                      : (modelData.count || 0)

            text: modelData.label || ""
            width: implicitWidth
            implicitHeight: bar.implicitHeight
            topInset: 0
            bottomInset: 0
            leftInset: 0
            rightInset: 0
            leftPadding: 0
            rightPadding: 0
            hoverEnabled: true

            HoverHandler { cursorShape: Qt.PointingHandCursor }

            contentItem: RowLayout {
                spacing: 6

                Label {
                    text: tab.text
                    textFormat: Text.PlainText
                    color: tab.active ? Theme.primary : Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                }

                Rectangle {
                    visible: tab.hasCount || tab.modelData.count !== undefined
                    implicitWidth: countLabel.implicitWidth + 12
                    implicitHeight: 18
                    radius: 9
                    color: Theme.neutralBg

                    Label {
                        id: countLabel
                        anchors.centerIn: parent
                        text: tab.count
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontMicro
                    }
                }
            }

            background: Rectangle {
                color: Theme.transparent

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 2
                    visible: tab.active
                    color: Theme.primary
                }
            }
        }
    }
}
