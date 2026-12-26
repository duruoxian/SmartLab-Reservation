pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 首页：问候 + 角色快捷入口 + 预约须知。
PageShell {
    id: root

    signal navigate(string key)

    readonly property var quickEntries: {
        var all = [
            { key: "equipment", name: "设备浏览", desc: "查看设备状态与可预约时段", roles: ["student", "teacher", "admin"] },
            { key: "myReservations", name: "我的预约", desc: "跟踪审批状态、签到与归还", roles: ["student", "teacher", "admin"] },
            { key: "teaching", name: "教学资源", desc: "核对任课、申报课次与统一领还", roles: ["teacher", "admin"] },
            { key: "notifications", name: "消息中心", desc: "查看审批结果、调课和到期提醒", roles: ["student", "teacher", "admin"] },
            { key: "approval", name: "审批工作台", desc: "处理申请、归还与违约", roles: ["admin"] },
            { key: "admin", name: "后台管理", desc: "管理设备台账和实验室", roles: ["admin"] },
            { key: "stats", name: "统计报表", desc: "查看设备使用及教学保障数据", roles: ["admin"] },
        ]
        var list = []
        for (var i = 0; i < all.length; ++i) {
            if (all[i].roles.indexOf(viewModel.user.role) >= 0)
                list.push(all[i])
        }
        return list
    }

    title: "工作台"

    ScrollView {
        id: dashboard
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            width: dashboard.availableWidth
            spacing: 16

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 125
                radius: Theme.radiusXl
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Theme.brandPanel }
                    GradientStop { position: 1; color: Theme.brandPanelEnd }
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 18
                    spacing: 13
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Label {
                            Layout.fillWidth: true
                            text: "你好，" + (viewModel.user.name || "")
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            font.pixelSize: Theme.fontDisplay
                            font.bold: true
                            color: Theme.textOnPrimary
                        }
                        Label {
                            text: new Date().toLocaleDateString(Qt.locale("zh_CN"), "yyyy年M月d日 dddd")
                            color: Theme.brandMuted
                            font.pixelSize: Theme.fontBody
                        }
                    }
                    AppButton {
                        text: "查找设备"
                        variant: "secondary"
                        onClicked: root.navigate("equipment")
                    }
                }
            }

            GridLayout {
                id: quickGrid
                Layout.fillWidth: true
                columnSpacing: 16
                rowSpacing: 16
                // 按可用宽度自适应列数：窄屏自动换行，管理员 5 张卡不再互相挤压。
                columns: root.width > 0
                         ? Math.max(1, Math.min(root.quickEntries.length,
                                                Math.floor(root.width / 220)))
                         : 1

                Repeater {
                    model: root.quickEntries

                    delegate: SectionCard {
                        id: quickCard
                        required property var modelData

                        Layout.fillWidth: true
                        implicitHeight: 108
                        clickable: true
                        onClicked: root.navigate(quickCard.modelData.key)

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4

                                Label {
                                    Layout.fillWidth: true
                                    text: quickCard.modelData.name
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    font.bold: true
                                }

                                Label {
                                    Layout.fillWidth: true
                                    text: quickCard.modelData.desc
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: Theme.textTertiary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontCaption
                                }
                            }

                            Label {
                                text: "›"
                                textFormat: Text.PlainText
                                color: Theme.primary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontPageTitle
                            }
                        }
                    }
                }
            }

            SectionCard {
                Layout.fillWidth: true
                title: "预约须知"

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 10

                    Repeater {
                        model: [
                            "可提前 1 到 14 天预约，按 30 分钟为一个时段计时。",
                            "单次预约时长 30 分钟至 8 小时，需选择首尾相接的连续时段。",
                            "预约开始前 2 小时以上可自助取消，开始前 2 小时内不可取消。",
                            "签到窗口为预约开始前后 15 分钟，开始后 15 分钟未签到将记违约。",
                            "累计违约 3 次将冻结预约权限 30 天，可在个人中心查看解冻时间。",
                        ]

                        delegate: RowLayout {
                            id: ruleRow

                            required property var modelData

                            Layout.fillWidth: true
                            spacing: 8

                            Rectangle {
                                implicitWidth: 4
                                implicitHeight: 4
                                radius: 2
                                color: Theme.neutralDot
                            }

                            Label {
                                Layout.fillWidth: true
                                text: ruleRow.modelData
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontSmall
                                lineHeight: Theme.lineHeightBody
                            }
                        }
                    }
                }
            }
        }
    }
}
