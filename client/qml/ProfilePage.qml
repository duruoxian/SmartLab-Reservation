import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F02 个人中心：账号概览 / 基本资料 / 账号安全三张卡片，单列最大宽 720。
PageShell {
    id: root

    readonly property var roleNames: ({ student: "学生", teacher: "教师", admin: "管理员" })

    function roleLabel(role) {
        return root.roleNames[role] || ""
    }

    function fillProfile() {
        college.text = viewModel.user.college || ""
        major.text = viewModel.user.major || ""
        phone.text = viewModel.user.phone || ""
    }

    Component.onCompleted: fillProfile()

    Connections {
        target: viewModel
        function onUserChanged() { root.fillProfile() }
        function onRecoveryCodeReady(code) { currentPassword.text = "" }
    }

    title: "个人中心"
    subtitle: "账号资料、预约权限与安全设置"

    ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ColumnLayout {
            width: Math.min(720, parent.width)
            x: Math.max(0, (parent.width - width) / 2)
            spacing: 16

            SectionCard {
                Layout.fillWidth: true

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 16

                    Avatar {
                        size: 48
                        name: viewModel.user.name || ""
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            Layout.fillWidth: true
                            text: viewModel.user.name || "未登录"
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSection
                            font.bold: true
                        }

                        Label {
                            Layout.fillWidth: true
                            text: (viewModel.user.user_no || "") + " · " + root.roleLabel(viewModel.user.role)
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textTertiary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSmall
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            StatusChip {
                                text: viewModel.user.booking_frozen ? "预约权限已冻结" : "预约权限正常"
                                tone: viewModel.user.booking_frozen ? "danger" : "success"
                            }

                            StatusChip {
                                text: "违约 " + (viewModel.user.violation_count || 0) + " 次"
                                tone: (viewModel.user.violation_count || 0) > 0 ? "warning" : "neutral"
                            }

                            Item { Layout.fillWidth: true }
                        }

                        Label {
                            Layout.fillWidth: true
                            visible: Boolean(viewModel.user.booking_frozen && viewModel.user.frozen_until)
                            text: "解冻时间："
                                  + (viewModel.user.frozen_until
                                     ? Qt.formatDateTime(new Date(viewModel.user.frozen_until * 1000),
                                                         "yyyy-MM-dd hh:mm")
                                     : "")
                            textFormat: Text.PlainText
                            color: Theme.textTertiary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontCaption
                        }
                    }
                }
            }

            SectionCard {
                Layout.fillWidth: true
                title: "基本资料"

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: 12
                    rowSpacing: 12

                    FormField { id: college; objectName: "profileCollege"; label: "学院"; maximumLength: 60 }
                    FormField { id: major; objectName: "profileMajor"; label: "专业"; maximumLength: 60 }
                    FormField { id: phone; objectName: "profilePhone"; label: "预留手机号"; maximumLength: 11 }
                }

                RowLayout {
                    Layout.fillWidth: true

                    Item { Layout.fillWidth: true }

                    AppButton {
                        objectName: "profileSave"
                        variant: "primary"
                        text: "保存资料"
                        enabled: !viewModel.submitting
                        onClicked: viewModel.updateProfile({
                            college: college.text,
                            major: major.text,
                            phone: phone.text
                        })
                    }
                }
            }

            SectionCard {
                Layout.fillWidth: true
                title: "账号安全"

                FormField {
                    id: currentPassword
                    objectName: "profileCurrentPassword"
                    label: "当前密码"
                    maximumLength: 32
                    echoMode: TextInput.Password
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: 12
                    rowSpacing: 12

                    FormField {
                        id: newPassword
                        objectName: "profileNewPassword"
                        label: "新密码"
                        maximumLength: 32
                        echoMode: TextInput.Password
                    }

                    FormField {
                        id: confirm
                        objectName: "profileConfirmPassword"
                        label: "确认新密码"
                        maximumLength: 32
                        echoMode: TextInput.Password
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Item { Layout.fillWidth: true }

                    AppButton {
                        objectName: "profileChangePassword"
                        variant: "primary"
                        text: "修改密码"
                        enabled: !viewModel.submitting && currentPassword.text.length > 0
                        onClicked: viewModel.changePassword(currentPassword.text,
                                                            newPassword.text, confirm.text)
                    }

                    AppButton {
                        variant: "secondary"
                        text: "生成新的恢复码"
                        enabled: !viewModel.submitting && currentPassword.text.length > 0
                        onClicked: viewModel.renewRecoveryCode(currentPassword.text)
                    }
                }
            }
        }
    }
}
