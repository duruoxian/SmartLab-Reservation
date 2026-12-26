pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F08 消息中心：未读轮询只更新侧栏与提示条，列表仅在用户操作或点击“刷新”时主动加载。
PageShell {
    id: root

    signal navigate(string key)

    property int pendingDeleteId: 0

    readonly property var readTabs: [
        { key: "all", label: "全部" },
        { key: "unread", label: "未读", countKey: "unread" },
        { key: "read", label: "已读" },
    ]
    readonly property var typeOptions: [
        { key: "", label: "全部类型" },
        { key: "reservation", label: "预约" },
        { key: "violation", label: "违约" },
        { key: "custody", label: "归还" },
        { key: "announcement", label: "公告" },
    ]

    function categoryLabel(type) {
        if (type === "reservation")
            return "预约"
        if (type === "violation")
            return "违约"
        if (type === "custody")
            return "归还"
        if (type === "announcement")
            return "公告"
        return "消息"
    }

    function categoryTone(type) {
        if (type === "reservation")
            return "primary"
        if (type === "violation")
            return "danger"
        if (type === "custody")
            return "success"
        if (type === "announcement")
            return "warning"
        return "neutral"
    }

    function emptyTitle() {
        if (notificationViewModel.readFilter === "unread")
            return "没有未读消息"
        if (notificationViewModel.readFilter === "read")
            return "没有已读消息"
        if (notificationViewModel.typeFilter.length > 0)
            return "暂无" + root.categoryLabel(notificationViewModel.typeFilter) + "消息"
        return "暂无消息"
    }

    function emptyDescription() {
        if (notificationViewModel.readFilter !== "all")
            return "可切换筛选条件查看其他消息。"
        if (notificationViewModel.typeFilter.length > 0)
            return "切换类型筛选或等待新的业务通知。"
        return "预约、审批、违约提醒与系统公告会在这里显示。"
    }

    function activateRow(item) {
        if (!item)
            return
        if (!item.is_read)
            notificationViewModel.markRead(item.id)
        if (item.reservation_id) {
            if (viewModel.user.role === "admin"
                    && (item.event_type === "reservation_created"
                        || item.event_type === "reservation_late_return"))
                root.navigate("approval")
            else
                root.navigate("myReservations")
        }
    }

    Component.onCompleted: notificationViewModel.load(1, "all", "")

    title: "消息中心"
    subtitle: "预约、审批、违约提醒与系统公告"

    actions: [
        AppButton {
            objectName: "markAllReadButton"
            variant: "secondary"
            compact: true
            text: "全部标为已读"
            enabled: notificationViewModel.unreadCount > 0 && !notificationViewModel.markingAll
            onClicked: notificationViewModel.markAllRead()
        },
        AppButton {
            objectName: "publishAnnouncementButton"
            visible: viewModel.user.role === "admin"
            variant: "primary"
            compact: true
            text: "发布公告"
            onClicked: {
                notificationViewModel.clearMessage()
                announcementTitleField.text = ""
                announcementContentField.text = ""
                announcementDialog.open()
            }
        }
    ]

    InfoBanner {
        visible: notificationViewModel.message.length > 0 && !announcementDialog.opened
        message: notificationViewModel.message
        error: notificationViewModel.error
        onClosed: notificationViewModel.clearMessage()
    }

    RowLayout {
        Layout.fillWidth: true
        visible: notificationViewModel.hasNew
        spacing: 8

        InfoBanner {
            Layout.fillWidth: true
            tone: "primary"
            closable: false
            message: "有新的消息"
        }

        AppButton {
            objectName: "refreshNotificationsButton"
            variant: "ghost"
            compact: true
            text: "刷新"
            onClicked: notificationViewModel.reload()
        }
    }

    FilterBar {
        Layout.fillWidth: true
        Layout.preferredHeight: 40

        AppTabBar {
            objectName: "notificationTabs"
            tabs: root.readTabs
            counts: ({ unread: notificationViewModel.unreadCount })
            onCurrentIndexChanged: {
                var entry = root.readTabs[currentIndex]
                if (entry === undefined)
                    return
                if (notificationViewModel.readFilter !== entry.key)
                    notificationViewModel.load(1, entry.key, notificationViewModel.typeFilter)
            }
        }

        AppComboBox {
            id: notificationTypeFilter
            objectName: "notificationTypeFilter"
            Accessible.name: "消息类型筛选"
            Layout.preferredWidth: 150
            model: root.typeOptions
            textRole: "label"
            onActivated: function (index) {
                notificationViewModel.load(1, notificationViewModel.readFilter,
                                            root.typeOptions[index].key)
            }
        }

        Item { Layout.fillWidth: true }
    }

    SectionCard {
        Layout.fillWidth: true
        Layout.fillHeight: true
        flush: true

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: 320

            EmptyState {
                anchors.fill: parent
                visible: !notificationViewModel.loading && notificationViewModel.items.length === 0
                framed: false
                title: root.emptyTitle()
                description: root.emptyDescription()
            }

            ListView {
                id: notificationList
                objectName: "notificationList"
                anchors.fill: parent
                clip: true
                model: notificationViewModel.items
                ScrollIndicator.vertical: ScrollIndicator {}

                delegate: ListRow {
                    id: notificationRow

                    required property var modelData
                    property bool expanded: false
                    readonly property bool acting:
                        notificationViewModel.actingIds.indexOf(modelData.id) >= 0
                    readonly property bool hasReservation: Boolean(modelData.reservation_id)

                    width: ListView.view ? ListView.view.width : 0
                    objectName: "notificationRow" + notificationRow.modelData.id
                    clickable: true
                    onClicked: {
                        root.activateRow(notificationRow.modelData)
                        if (!notificationRow.hasReservation)
                            notificationRow.expanded = !notificationRow.expanded
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12

                        Item {
                            Layout.alignment: Qt.AlignTop
                            Layout.topMargin: 6
                            Layout.preferredWidth: 8
                            Layout.preferredHeight: 8

                            Rectangle {
                                objectName: "unreadDot" + notificationRow.modelData.id
                                anchors.centerIn: parent
                                width: 8
                                height: 8
                                radius: 4
                                visible: !notificationRow.modelData.is_read
                                color: Theme.primary
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8

                                Label {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 80
                                    text: notificationRow.modelData.title || ""
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: notificationRow.modelData.is_read
                                           ? Theme.textSecondary : Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    font.bold: !notificationRow.modelData.is_read
                                }

                                StatusChip {
                                    text: root.categoryLabel(notificationRow.modelData.type)
                                    tone: root.categoryTone(notificationRow.modelData.type)
                                }

                                Label {
                                    text: notificationRow.modelData.created_at_local || ""
                                    textFormat: Text.PlainText
                                    color: Theme.textTertiary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontCaption
                                }
                            }

                            Label {
                                id: bodyLabel
                                Layout.fillWidth: true
                                text: notificationRow.modelData.content || ""
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                maximumLineCount: notificationRow.expanded ? 0x7fffffff : 3
                                elide: Text.ElideRight
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontSmall
                                lineHeight: Theme.lineHeightBody
                            }
                        }

                        Item {
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: 200
                            Layout.preferredHeight: Theme.controlHeightSm

                            RowLayout {
                                anchors.top: parent.top
                                anchors.right: parent.right
                                spacing: 4

                                AppButton {
                                    objectName: "expandNotification" + notificationRow.modelData.id
                                    variant: "ghost"
                                    compact: true
                                    visible: bodyLabel.truncated || notificationRow.expanded
                                    text: notificationRow.expanded ? "收起" : "展开"
                                    onClicked: notificationRow.expanded = !notificationRow.expanded
                                }

                                AppButton {
                                    objectName: "markReadButton" + notificationRow.modelData.id
                                    variant: "ghost"
                                    compact: true
                                    visible: !notificationRow.modelData.is_read
                                    enabled: !notificationRow.acting
                                    text: "标为已读"
                                    onClicked: notificationViewModel.markRead(
                                                   notificationRow.modelData.id)
                                }

                                AppButton {
                                    objectName: "deleteNotificationButton" + notificationRow.modelData.id
                                    variant: "ghost"
                                    compact: true
                                    enabled: !notificationRow.acting
                                    text: "删除"
                                    onClicked: {
                                        root.pendingDeleteId = notificationRow.modelData.id
                                        deleteNotificationDialog.open()
                                    }
                                }
                            }
                        }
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
                total: notificationViewModel.total
                page: notificationViewModel.page
                hasMore: notificationViewModel.hasMore
                busy: notificationViewModel.loading
                onPageRequested: function (p) {
                    notificationViewModel.load(p, notificationViewModel.readFilter,
                                                notificationViewModel.typeFilter)
                }
            }
        }
    }

    ConfirmDialog {
        id: deleteNotificationDialog
        objectName: "deleteNotificationDialog"
        title: "删除消息"
        danger: true
        confirmText: "删除"
        message: "确定删除这条消息吗？删除后不可恢复，且不影响其他收件人的消息。"
        onConfirmed: notificationViewModel.remove(root.pendingDeleteId)
        onClosed: root.pendingDeleteId = 0
    }

    Dialog {
        id: announcementDialog
        objectName: "announcementDialog"
        anchors.centerIn: parent
        width: 480
        modal: true
        padding: 0
        header: null
        footer: null
        topPadding: 0
        closePolicy: Popup.CloseOnEscape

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
                spacing: 8

                Label {
                    Layout.fillWidth: true
                    text: "发布公告"
                    textFormat: Text.PlainText
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSection
                    font.bold: true
                }

                Label {
                    Layout.fillWidth: true
                    text: "公告将发送给所有启用账号的用户，约 1 分钟内送达。"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    lineHeight: Theme.lineHeightBody
                }

                Label {
                    Layout.topMargin: 4
                    text: "公告标题（1～50 字）"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }

                AppTextField {
                    id: announcementTitleField
                    objectName: "announcementTitleField"
                    Layout.fillWidth: true
                    maximumLength: 50
                    placeholderText: "请输入公告标题"
                    Accessible.name: "公告标题"
                }

                Label {
                    Layout.topMargin: 4
                    text: "公告正文（1～500 字）"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }

                AppTextArea {
                    id: announcementContentField
                    objectName: "announcementContentField"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 160
                    maxLength: 500
                    placeholderText: "请输入公告正文"
                    Accessible.name: "公告正文"
                }

                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignRight
                    text: announcementContentField.text.length + " / 500"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
            }

            InfoBanner {
                Layout.fillWidth: true
                Layout.leftMargin: 24
                Layout.rightMargin: 24
                Layout.bottomMargin: 12
                visible: notificationViewModel.error && notificationViewModel.message.length > 0
                         && announcementDialog.opened
                message: notificationViewModel.message
                error: notificationViewModel.error
                onClosed: notificationViewModel.clearMessage()
            }

            RowLayout {
                Layout.alignment: Qt.AlignRight
                Layout.margins: 24
                Layout.topMargin: 0
                spacing: 8

                AppButton {
                    variant: "secondary"
                    text: "取消"
                    onClicked: announcementDialog.reject()
                }

                AppButton {
                    objectName: "announcementSubmit"
                    variant: "primary"
                    text: notificationViewModel.publishing ? "发布中..." : "发布"
                    enabled: announcementTitleField.text.trim().length > 0
                             && announcementContentField.text.trim().length > 0
                             && !notificationViewModel.publishing
                    onClicked: {
                        // accept() 会立即触发 onClosed 清空输入，先取局部变量再提交。
                        var title = announcementTitleField.text
                        var content = announcementContentField.text
                        notificationViewModel.clearMessage()
                        notificationViewModel.publishAnnouncement(title, content)
                    }
                }
            }
        }

        onClosed: {
            announcementTitleField.text = ""
            announcementContentField.text = ""
        }
    }

    Connections {
        target: notificationViewModel
        function onAnnouncementPublished() {
            announcementDialog.accept()
        }
    }
}
