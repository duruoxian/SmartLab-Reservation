pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import SmartLab.ui

// 工作区导航壳：页面注册表驱动，按角色过滤侧栏入口。
// 内容区最大宽度 1200 并水平居中；全局提示条位于内容区顶部。
ApplicationWindow {
    id: window

    width: 1280
    height: 800
    minimumWidth: 960
    minimumHeight: 640
    visible: true
    title: "智约实验室设备预约系统"
    color: Theme.canvas
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontBody
    palette.highlight: Theme.primary

    // Material 风格主题色：控件（按钮、下拉框、对话框、滚动条）随主题统一着色
    Material.theme: Material.Light
    Material.primary: Theme.primary
    Material.accent: Theme.primary
    Material.background: Theme.canvas
    Material.foreground: Theme.textPrimary

    readonly property bool admin: viewModel.user.role === "admin"
    readonly property var roleNames: ({student: "学生", teacher: "教师", admin: "管理员"})

    // 页面注册表：nav=false 表示不进侧栏（由业务页跳转进入）；
    // section 用于侧栏分组标题；ready=false 表示模块尚未接入，展示规划占位。
    readonly property var pageRegistry: [
        { key: "home",               title: "首页",       page: "",    roles: ["student", "teacher", "admin"], ready: true,  section: "功能" },
        { key: "equipment",          title: "设备浏览",   page: "F03", roles: ["student", "teacher", "admin"], ready: true,  section: "功能" },
        { key: "equipmentDetail",    title: "设备详情",   page: "F04", roles: ["student", "teacher", "admin"], ready: true,  nav: false },
        { key: "reservationCreate",  title: "预约申请",   page: "F05", roles: ["student", "teacher", "admin"], ready: true,  nav: false },
        { key: "myReservations",     title: "我的预约",   page: "F06", roles: ["student", "teacher", "admin"], ready: true,  section: "功能" },
        { key: "notifications",      title: "消息中心",   page: "F08", roles: ["student", "teacher", "admin"], ready: true,  section: "功能" },
        { key: "profile",            title: "个人中心",   page: "F02", roles: ["student", "teacher", "admin"], ready: true,  section: "功能" },
        { key: "teaching", title: "教学资源", roles: ["admin", "teacher"], ready: true, section: "功能" },
        { key: "approval",           title: "审批工作台", page: "F07", roles: ["admin"], ready: true,  section: "管理" },
        { key: "admin",              title: "后台管理",   page: "F09", roles: ["admin"], ready: true, section: "管理" },
        { key: "stats",              title: "统计报表",   page: "F10", roles: ["admin"], ready: true, section: "管理" },
        { key: "roles",              title: "角色管理",   page: "",    roles: ["admin"], ready: true,  section: "管理" },
    ]

    property string page: "home"
    property int selectedEquipmentId: 0
    signal reopenModule()

    function pageEntry(key) {
        for (let i = 0; i < pageRegistry.length; ++i)
            if (pageRegistry[i].key === key)
                return pageRegistry[i]
        return pageRegistry[0]
    }

    function pageAllowed(key) {
        return pageRegistry.some(function (entry) {
            return entry.key === key && entry.roles.indexOf(viewModel.user.role) >= 0
        })
    }

    function navigate(key) {
        viewModel.clearMessage()
        if (key === "profile")
            viewModel.refreshProfile()
        if (window.page === key)
            window.reopenModule()
        else
            window.page = key
    }

    function openEquipmentDetail(equipmentId) {
        window.selectedEquipmentId = equipmentId
        window.navigate("equipmentDetail")
    }

    readonly property var pageComponents: ({
        home: homeComponent,
        equipment: equipmentComponent,
        equipmentDetail: equipmentDetailComponent,
        reservationCreate: reservationCreateComponent,
        myReservations: myReservationsComponent,
        notifications: notificationsComponent,
        profile: profileComponent,
        approval: approvalComponent,
        admin: adminComponent,
        stats: statsComponent,
        teaching: teachingComponent,
        roles: rolesComponent,
    })

    Loader {
        anchors.fill: parent
        sourceComponent: viewModel.loggedIn ? workspacePage : authPage
    }

    Connections {
        target: viewModel
        function onUserChanged() {
            if (!viewModel.loggedIn || !window.pageAllowed(window.page))
                window.page = "home"
        }
        function onRecoveryCodeReady(code) {
            recoveryValue.text = code
            recoveryDialog.open()
        }
    }

    Dialog {
        id: recoveryDialog
        objectName: "recoveryDialog"
        anchors.centerIn: parent
        width: Theme.dialogWidth
        modal: true
        closePolicy: Popup.NoAutoClose
        padding: 0
        header: null
        footer: null
        topPadding: 0

        Overlay.modal: Rectangle { color: Theme.scrim }

        background: Rectangle {
            radius: Theme.radiusXl
            color: Theme.surface
        }

        contentItem: ColumnLayout {
            spacing: 0

            ColumnLayout {
                Layout.fillWidth: true
                Layout.margins: 24
                Layout.bottomMargin: 16
                spacing: 12

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Label {
                        Layout.fillWidth: true
                        text: "保存你的恢复码"
                        textFormat: Text.PlainText
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSection
                        font.bold: true
                    }
                    StatusChip { text: "仅显示一次"; tone: "warning" }
                }

                Label {
                    Layout.fillWidth: true
                    text: "恢复码只显示这一次。请复制后保存在安全的地方，找回密码时需要使用；关闭后无法再次查看。"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                    lineHeight: Theme.lineHeightBody
                }

                TextField {
                    id: recoveryValue
                    objectName: "recoveryValue"
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    Layout.preferredHeight: 40
                    readOnly: true
                    selectByMouse: true
                    Accessible.name: "一次性恢复码"
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fontBody
                    color: Theme.textPrimary
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: TextInput.AlignVCenter
                    background: Rectangle {
                        radius: Theme.radiusMd
                        color: Theme.surfaceMuted
                        border.color: Theme.primaryBorder
                        border.width: 1
                    }
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignRight
                Layout.margins: 24
                Layout.topMargin: 0
                spacing: 8

                AppButton {
                    variant: "secondary"
                    text: "复制恢复码"
                    onClicked: {
                        recoveryValue.selectAll()
                        recoveryValue.copy()
                    }
                }
                AppButton {
                    variant: "primary"
                    text: "我已保存"
                    onClicked: recoveryDialog.accept()
                }
            }
        }

        onClosed: recoveryValue.clear()
    }

    Component { id: authPage; AuthPage {} }

    Component {
        id: workspacePage
        RowLayout {
            spacing: 0

            NavSidebar {
                Layout.preferredWidth: Theme.sidebarWidth
                Layout.fillHeight: true
                registry: window.pageRegistry
                role: viewModel.user.role
                currentPage: window.page
                userName: viewModel.user.name || ""
                roleLabel: window.roleNames[viewModel.user.role] || ""
                unreadCount: notificationViewModel.unreadCount
                onNavigate: function (key) { window.navigate(key) }
                onLogoutRequested: viewModel.logout()
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.top: parent.top
                    anchors.topMargin: 28
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 24
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width - 64, Theme.contentMaxWidth)
                    spacing: 16

                    InfoBanner {
                        visible: viewModel.message.length > 0
                        message: viewModel.message
                        error: viewModel.error
                        onClosed: viewModel.clearMessage()
                    }

                    Loader {
                        id: moduleLoader
                        asynchronous: true
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        sourceComponent: window.pageComponents[window.page] || homeComponent

                        Connections {
                            target: window
                            function onReopenModule() {
                                moduleLoader.active = false
                                moduleLoader.active = true
                            }
                        }
                    }
                }
            }
        }
    }

    Component { id: homeComponent; HomePage { onNavigate: function (key) { window.navigate(key) } } }
    Component { id: profileComponent; ProfilePage {} }
    Component { id: rolesComponent; RolePage {} }
    Component { id: equipmentComponent; EquipmentPage { onOpenDetail: function (id) { window.openEquipmentDetail(id) } } }
    Component {
        id: equipmentDetailComponent
        EquipmentDetailPage {
            equipmentId: window.selectedEquipmentId
            onBackRequested: window.navigate("equipment")
            onCreateReservationRequested: window.navigate("reservationCreate")
        }
    }
    Component {
        id: reservationCreateComponent
        ReservationCreatePage {
            onBackRequested: window.navigate("equipmentDetail")
            onSubmitSucceeded: window.navigate("myReservations")
        }
    }
    Component { id: myReservationsComponent; MyReservationsPage {} }
    Component { id: approvalComponent; ApprovalPage {} }
    Component {
        id: notificationsComponent
        NotificationPage { onNavigate: function (key) { window.navigate(key) } }
    }
    Component { id: adminComponent; AdminPage {} }
    Component { id: statsComponent; StatsPage {} }
    Component { id: teachingComponent; TeachingPage {} }
}
