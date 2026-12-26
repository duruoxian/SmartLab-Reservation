pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import SmartLab.ui

// 浅色侧栏：220 宽，按角色过滤页面注册表并按 section 分组；
// 选中项为浅主色底 + 最左 3×16 主色指示条；底部为用户信息与退出。
Rectangle {
    id: sidebar

    property var registry: []
    property string role: ""
    property string currentPage: "home"
    property string userName: ""
    property string roleLabel: ""
    property int unreadCount: 0

    signal navigate(string key)
    signal logoutRequested()

    readonly property var navModel: {
        var rows = []
        var current = ""
        for (var i = 0; i < registry.length; ++i) {
            var entry = registry[i]
            if (entry.nav === false || entry.roles.indexOf(role) < 0)
                continue
            var section = entry.section || "功能"
            if (section !== current) {
                rows.push({ header: section })
                current = section
            }
            rows.push(entry)
        }
        return rows
    }

    color: Theme.sidebar
    Material.foreground: Theme.textSecondary

    Rectangle {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 1
        color: Theme.border
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 16
        anchors.bottomMargin: 12
        spacing: 2

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 14
            spacing: 10

            Image {
                Layout.preferredWidth: 38
                Layout.preferredHeight: 38
                source: "qrc:/smartlab/assets/smartlab.png"
                fillMode: Image.PreserveAspectFit
                mipmap: true
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                Label {
                    text: "智约"
                    textFormat: Text.PlainText
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSection
                    font.bold: true
                }

                Label {
                    text: "实验室设备预约系统"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
            }
        }

        Repeater {
            model: sidebar.navModel

            delegate: Item {
                id: row

                required property var modelData

                readonly property bool isHeader: modelData.header !== undefined

                Layout.fillWidth: true
                Layout.preferredHeight: row.isHeader ? 26 : Theme.navItemHeight

                Label {
                    visible: row.isHeader
                    anchors.left: parent.left
                    anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.isHeader ? row.modelData.header : ""
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }

                Item {
                    id: navItem
                    visible: !row.isHeader
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: Theme.navItemHeight
                    objectName: row.isHeader ? "" : row.modelData.key + "Navigation"

                    readonly property bool active: sidebar.currentPage === row.modelData.key

                    Rectangle {
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        width: 3
                        height: 16
                        radius: 1.5
                        visible: navItem.active
                        color: Theme.primary
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: 12
                        anchors.rightMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        height: parent.height
                        radius: Theme.radiusMd
                        color: navItem.active ? Theme.primarySoft
                             : pointer.containsMouse ? Theme.surfaceHover
                             : Theme.transparent

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 8
                            spacing: 8

                            Label {
                                Layout.fillWidth: true
                                text: row.modelData.title || ""
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: navItem.active ? Theme.primary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontBody
                            }

                            Rectangle {
                                objectName: !row.isHeader && row.modelData.key === "notifications"
                                            ? "notificationsUnreadBadge" : ""
                                visible: row.modelData.key === "notifications"
                                         && sidebar.unreadCount > 0
                                implicitWidth: Math.max(18, badgeText.implicitWidth + 10)
                                implicitHeight: 18
                                radius: 9
                                color: Theme.primary

                                Label {
                                    id: badgeText
                                    anchors.centerIn: parent
                                    text: sidebar.unreadCount > 99
                                          ? "99+" : String(sidebar.unreadCount)
                                    textFormat: Text.PlainText
                                    color: Theme.textOnPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontMicro
                                }
                            }

                            Label {
                                visible: !row.modelData.ready
                                text: "规划中"
                                textFormat: Text.PlainText
                                color: Theme.textDisabled
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontMicro
                            }
                        }
                    }

                    MouseArea {
                        id: pointer
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: sidebar.navigate(row.modelData.key)
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }

        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 10
            Layout.preferredHeight: 1
            color: Theme.divider
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 12
            spacing: 8

            Avatar {
                size: 32
                name: sidebar.userName
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                Label {
                    Layout.fillWidth: true
                    text: sidebar.userName
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }

                Label {
                    text: sidebar.roleLabel
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
            }

            AppButton {
                objectName: "logoutButton"
                variant: "ghost"
                compact: true
                implicitWidth: 52
                text: "退出"
                onClicked: sidebar.logoutRequested()
            }
        }
    }
}
