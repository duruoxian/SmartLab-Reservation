pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 角色管理：搜索账号 + flush 表格（用户 / 账号 / 状态 / 角色 / 操作）。
PageShell {
    id: root

    property string searchText: ""
    readonly property var roleCodes: ["student", "teacher", "admin"]
    readonly property var roleLabels: ["学生", "教师", "管理员"]

    function submitSearch() {
        root.searchText = searchField.text
        viewModel.loadAccounts(root.searchText, 1)
    }

    Component.onCompleted: viewModel.loadAccounts("", 1)

    title: "角色管理"
    subtitle: "查询账号并调整学生 / 教师 / 管理员角色"

    FilterBar {
        Layout.fillWidth: true

        AppTextField {
            id: searchField
            objectName: "roleSearch"
            Layout.preferredWidth: 320
            maximumLength: 60
            placeholderText: "搜索学号、工号或姓名"
            Accessible.name: "搜索账号或姓名"
            onAccepted: root.submitSearch()
        }

        AppButton {
            objectName: "roleSearchSubmit"
            variant: "secondary"
            text: "搜索"
            enabled: !viewModel.loadingAccounts
            onClicked: root.submitSearch()
        }

        Item { Layout.fillWidth: true }
    }

    SectionCard {
        Layout.fillWidth: true
        Layout.fillHeight: true
        flush: true

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.tableHeaderHeight
            color: Theme.surfaceMuted

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                spacing: 16

                Label {
                    Layout.fillWidth: true
                    text: "用户"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 140
                    text: "账号"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 90
                    text: "状态"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 132
                    text: "角色"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 100
                    text: "操作"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Label {
                anchors.centerIn: parent
                visible: viewModel.accounts.length === 0
                text: viewModel.loadingAccounts ? "正在加载账号…" : "没有匹配的账号"
                textFormat: Text.PlainText
                color: Theme.textTertiary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
            }

            ListView {
                id: accountList
                anchors.fill: parent
                clip: true
                model: viewModel.accounts
                ScrollIndicator.vertical: ScrollIndicator {}

                delegate: Item {
                    id: accountRow

                    required property var modelData

                    width: ListView.view ? ListView.view.width : 0
                    height: Theme.rowMinHeight

                    Rectangle {
                        anchors.fill: parent
                        color: rowPointer.containsMouse ? Theme.surfaceMuted : Theme.transparent
                    }

                    MouseArea {
                        id: rowPointer
                        anchors.fill: parent
                        hoverEnabled: true
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16
                        anchors.rightMargin: 16
                        spacing: 16

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            Avatar {
                                size: 28
                                name: accountRow.modelData.name || ""
                            }

                            Label {
                                Layout.fillWidth: true
                                text: accountRow.modelData.name
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontBody
                            }
                        }

                        Label {
                            Layout.preferredWidth: 140
                            text: accountRow.modelData.user_no
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textSecondary
                            font.family: Theme.fontMono
                            font.pixelSize: Theme.fontSmall
                        }

                        Item {
                            Layout.preferredWidth: 90
                            Layout.preferredHeight: 22

                            StatusChip {
                                dot: true
                                anchors.verticalCenter: parent.verticalCenter
                                text: accountRow.modelData.status
                                tone: accountRow.modelData.status === "启用" ? "success" : "danger"
                            }
                        }

                        AppComboBox {
                            id: roleChoice
                            objectName: "roleChoice" + accountRow.modelData.id
                            Layout.preferredWidth: 132
                            Accessible.name: "用户角色"
                            model: root.roleLabels
                            currentIndex: root.roleCodes.indexOf(accountRow.modelData.role)
                            enabled: !viewModel.submitting && accountRow.modelData.id !== viewModel.user.id
                        }

                        Item {
                            Layout.preferredWidth: 100
                            Layout.preferredHeight: Theme.controlHeightSm

                            AppButton {
                                objectName: "roleSave" + accountRow.modelData.id
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                variant: accountRow.modelData.id === viewModel.user.id
                                         ? "ghost" : "secondary"
                                compact: true
                                text: accountRow.modelData.id === viewModel.user.id ? "当前用户" : "保存"
                                enabled: accountRow.modelData.id !== viewModel.user.id
                                         && roleChoice.enabled
                                         && root.roleCodes[roleChoice.currentIndex]
                                            !== accountRow.modelData.role
                                onClicked: viewModel.changeRole(accountRow.modelData.id,
                                                                root.roleCodes[roleChoice.currentIndex])
                            }
                        }
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: Theme.divider
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Theme.divider
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 10
            Layout.bottomMargin: 10

            PaginationBar {
                page: viewModel.page
                hasMore: viewModel.hasMore
                busy: viewModel.busy
                onPageRequested: function (page) {
                    viewModel.loadAccounts(root.searchText, page)
                }
            }
        }
    }
}
