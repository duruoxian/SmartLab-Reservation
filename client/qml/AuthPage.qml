pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// 登录 / 注册 / 找回密码：canvas 背景居中单卡，登录 400 宽，注册与找回 560 宽。
Item {
    id: root

    property string rememberedNumber: ""

    component AuthTab: TabButton {
        id: tab

        implicitHeight: Theme.controlHeight
        topInset: 0
        bottomInset: 0
        leftInset: 0
        rightInset: 0
        leftPadding: 4
        rightPadding: 4
        hoverEnabled: true

        HoverHandler { cursorShape: Qt.PointingHandCursor }

        contentItem: Label {
            text: tab.text
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            color: tab.checked ? Theme.primary : Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
        }

        background: Rectangle {
            radius: Theme.radiusSm
            color: tab.checked ? Theme.surface
                 : tab.hovered ? Theme.surfaceHover
                 : Theme.transparent
            border.color: tab.checked ? Theme.border : Theme.transparent
            border.width: 1
        }
    }

    component SubmitButton: AppButton {
        Layout.fillWidth: true
        implicitHeight: 40
        variant: "primary"
    }

    Connections {
        target: viewModel
        function onRegistered(userNo) {
            root.rememberedNumber = userNo
            tabs.currentIndex = 0
        }
        function onPasswordReset(userNo) {
            root.rememberedNumber = userNo
            tabs.currentIndex = 0
        }
    }

    Flickable {
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: pageColumn.implicitHeight + 64
        boundsBehavior: Flickable.StopAtBounds
        ScrollIndicator.vertical: ScrollIndicator {}

        ColumnLayout {
            id: pageColumn

            x: Math.max(0, (root.width - width) / 2)
            y: 32
            width: tabs.currentIndex === 0 ? 400 : 560
            spacing: 20

            ColumnLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: 6

                Rectangle {
                    Layout.alignment: Qt.AlignHCenter
                    implicitWidth: 28
                    implicitHeight: 28
                    radius: Theme.radiusMd
                    color: Theme.primary

                    Label {
                        anchors.centerIn: parent
                        text: "智"
                        textFormat: Text.PlainText
                        color: Theme.textOnPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSection
                        font.bold: true
                    }
                }

                Label {
                    Layout.alignment: Qt.AlignHCenter
                    text: "智约"
                    textFormat: Text.PlainText
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontPageTitle
                    font.bold: true
                }

                Label {
                    Layout.alignment: Qt.AlignHCenter
                    text: "实验室设备预约管理系统"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: cardColumn.implicitHeight + 64
                radius: Theme.radiusXl
                color: Theme.surface
                border.color: Theme.border
                border.width: 1

                ColumnLayout {
                    id: cardColumn
                    anchors.fill: parent
                    anchors.margins: 32
                    spacing: 16

                    Label {
                        text: ["登录账号", "注册账号", "找回密码"][tabs.currentIndex]
                        textFormat: Text.PlainText
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontPageTitle
                        font.bold: true
                    }

                    TabBar {
                        id: tabs
                        objectName: "authTabs"
                        Layout.fillWidth: true
                        enabled: !viewModel.busy
                        padding: 4
                        spacing: 4

                        background: Rectangle {
                            radius: Theme.radiusMd
                            color: Theme.neutralBg
                        }

                        AuthTab { text: "登录" }
                        AuthTab { text: "注册" }
                        AuthTab { text: "找回密码" }

                        onCurrentIndexChanged: {
                            viewModel.clearMessage()
                            if (currentIndex === 1 && viewModel.roles.length === 0)
                                viewModel.loadRoles()
                        }
                    }

                    InfoBanner {
                        visible: viewModel.message.length > 0
                        message: viewModel.message
                        error: viewModel.error
                        tone: viewModel.error ? "danger" : "success"
                        closable: false
                    }

                    Loader {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        sourceComponent: [loginForm, registerForm, resetForm][tabs.currentIndex]
                    }
                }
            }

            Label {
                Layout.alignment: Qt.AlignHCenter
                text: "智约 · 软件项目管理课程第 9 组"
                textFormat: Text.PlainText
                color: Theme.textDisabled
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontCaption
            }
        }
    }

    Component {
        id: loginForm
        ColumnLayout {
            spacing: 14

            FormField {
                id: loginField
                objectName: "loginAccount"
                label: "学号或工号"
                placeholderText: "8 至 12 位字母或数字"
                maximumLength: 12
                text: root.rememberedNumber
            }

            FormField {
                id: loginPassword
                objectName: "loginPassword"
                label: "密码"
                echoMode: TextInput.Password
                onAccepted: viewModel.login(loginField.text, text)
            }

            Item { Layout.preferredHeight: 2 }

            SubmitButton {
                objectName: "loginSubmit"
                text: viewModel.busy ? "正在登录…" : "登录"
                onClicked: viewModel.login(loginField.text, loginPassword.text)
            }
        }
    }

    Component {
        id: registerForm
        ColumnLayout {
            spacing: 12

            GridLayout {
                columns: 2
                Layout.fillWidth: true
                columnSpacing: 14
                rowSpacing: 10

                FormField { id: registerNumber; objectName: "registerAccount"; label: "学号或工号"; maximumLength: 12 }
                FormField { id: registerName; objectName: "registerName"; label: "姓名"; maximumLength: 20 }
                FormField { id: registerCollege; objectName: "registerCollege"; label: "学院"; maximumLength: 60 }
                FormField { id: registerMajor; objectName: "registerMajor"; label: "专业"; maximumLength: 60 }
                FormField { id: registerPhone; objectName: "registerPhone"; label: "预留手机号"; maximumLength: 11 }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6

                    Label {
                        text: "角色"
                        textFormat: Text.PlainText
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSmall
                    }

                    AppComboBox {
                        id: roleChoice
                        objectName: "registerRole"
                        Accessible.name: "注册角色"
                        Layout.fillWidth: true
                        model: viewModel.roles
                        textRole: "name"
                        valueRole: "code"
                    }
                }

                FormField {
                    id: registerPassword
                    objectName: "registerPassword"
                    label: "密码"
                    placeholderText: "8 至 32 位，包含字母和数字"
                    maximumLength: 32
                    echoMode: TextInput.Password
                }

                FormField {
                    id: registerConfirm
                    objectName: "registerConfirm"
                    label: "确认密码"
                    maximumLength: 32
                    echoMode: TextInput.Password
                }
            }

            AppButton {
                variant: "ghost"
                visible: viewModel.roles.length === 0 && !viewModel.busy
                text: "加载可注册角色"
                Layout.alignment: Qt.AlignHCenter
                onClicked: viewModel.loadRoles()
            }

            SubmitButton {
                objectName: "registerSubmit"
                text: viewModel.busy ? "正在提交…" : "创建账号"
                enabled: !viewModel.busy && roleChoice.currentIndex >= 0
                onClicked: viewModel.registerAccount({
                    user_no: registerNumber.text, name: registerName.text, role: roleChoice.currentValue,
                    college: registerCollege.text, major: registerMajor.text, phone: registerPhone.text,
                    password: registerPassword.text
                }, registerConfirm.text)
            }
        }
    }

    Component {
        id: resetForm
        ColumnLayout {
            spacing: 12

            Label {
                Layout.fillWidth: true
                text: "使用注册时保存的一次性恢复码。"
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.textTertiary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSmall
            }

            GridLayout {
                columns: 2
                Layout.fillWidth: true
                columnSpacing: 14
                rowSpacing: 10

                FormField { id: resetNumber; objectName: "resetAccount"; label: "学号或工号"; maximumLength: 12 }
                FormField { id: resetPhone; objectName: "resetPhone"; label: "预留手机号"; maximumLength: 11 }

                FormField {
                    id: resetKey
                    objectName: "resetCode"
                    Layout.columnSpan: 2
                    label: "一次性恢复码"
                    maximumLength: 24
                    echoMode: TextInput.Password
                }

                FormField { id: nextPassword; objectName: "resetPassword"; label: "新密码"; maximumLength: 32; echoMode: TextInput.Password }
                FormField { id: nextConfirm; objectName: "resetConfirm"; label: "确认新密码"; maximumLength: 32; echoMode: TextInput.Password }
            }

            SubmitButton {
                objectName: "resetSubmit"
                text: viewModel.busy ? "正在提交…" : "重置密码"
                onClicked: viewModel.resetPassword({
                    user_no: resetNumber.text, phone: resetPhone.text, recovery_code: resetKey.text,
                    new_password: nextPassword.text
                }, nextConfirm.text)
            }
        }
    }
}
