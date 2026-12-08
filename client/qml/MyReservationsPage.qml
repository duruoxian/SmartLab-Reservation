import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F06 我的预约页 —— M03
// 状态 TabBar（含各状态计数）、预约卡片列表、自助取消（距开始 2 小时以上，可选原因）与分页；
// 签到与归还操作入口随 M04 接入。
PageShell {
    id: root

    property string currentStatus: ""
    readonly property int pageSize: 10

    function statusLabel(status) {
        switch (status) {
        case "pending": return "待审批"
        case "approved": return "已批准"
        case "rejected": return "已驳回"
        case "in_use": return "使用中"
        case "completed": return "已完成"
        case "cancelled": return "已取消"
        case "violated": return "已违约"
        default: return status || "未知"
        }
    }

    function statusTone(status) {
        switch (status) {
        case "pending": return "warning"
        case "approved": return "success"
        case "rejected": return "danger"
        case "in_use": return "primary"
        case "completed": return "neutral"
        case "cancelled": return "neutral"
        case "violated": return "danger"
        default: return "neutral"
        }
    }

    function blockReasonLabel(reason) {
        if (reason === "cancel_deadline_passed")
            return "距开始不足 2 小时，不可自助取消"
        if (reason === "status_not_cancellable")
            return "当前状态不可自助取消"
        return ""
    }

    readonly property var tabModel: {
        var counts = reservationViewModel.statusCounts || {}
        var names = {
            pending: "待审批", approved: "已批准", rejected: "已驳回", in_use: "使用中",
            completed: "已完成", cancelled: "已取消", violated: "已违约",
        }
        var keys = ["pending", "approved", "rejected", "in_use", "completed", "cancelled", "violated"]
        var rows = [{ key: "", label: "全部", count: counts.all || 0 }]
        for (var i = 0; i < keys.length; ++i)
            rows.push({ key: keys[i], label: names[keys[i]], count: counts[keys[i]] || 0 })
        return rows
    }

    function fetchList(page) {
        reservationViewModel.loadMyReservations(page, root.currentStatus)
    }

    Component.onCompleted: root.fetchList(1)

    title: "我的预约"
    subtitle: "本人预约记录、状态跟踪与自助取消（距开始 2 小时以上）"
    badge: "M03"

    actions: [
        AppButton {
            variant: "tonal"
            compact: true
            text: reservationViewModel.loadingList ? "刷新中..." : "刷新"
            onClicked: root.fetchList(reservationViewModel.page)
        }
    ]

    InfoBanner {
        Layout.fillWidth: true
        visible: reservationViewModel.message.length > 0
        message: reservationViewModel.message
        error: reservationViewModel.error
        onClosed: reservationViewModel.clearMessage()
    }

    Connections {
        target: reservationViewModel
        function onCancelled(reservationId) {
            cancelDialog.close()
        }
    }

    SectionCard {
        Layout.fillWidth: true

        TabBar {
            id: statusTabs
            Layout.fillWidth: true

            Repeater {
                model: root.tabModel
                delegate: TabButton {
                    id: tab
                    required property var modelData
                    readonly property bool active: statusTabs.currentIndex === index

                    width: Math.max(implicitWidth, 84)
                    text: tab.modelData.label + " " + tab.modelData.count

                    contentItem: Label {
                        text: tab.text
                        textFormat: Text.PlainText
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        color: tab.active ? Theme.primary : Theme.textSecondary
                        font.pixelSize: 13
                        font.bold: tab.active
                    }

                    background: Rectangle {
                        radius: Theme.radius
                        color: tab.active ? Theme.tint(Theme.primary, 0.10)
                                          : (tab.hovered ? Theme.surfaceHover : "transparent")
                    }
                }
            }

            onCurrentIndexChanged: {
                var entry = root.tabModel[statusTabs.currentIndex]
                if (entry === undefined)
                    return
                if (root.currentStatus !== entry.key) {
                    root.currentStatus = entry.key
                    root.fetchList(1)
                }
            }
        }

        Label {
            Layout.topMargin: 10
            visible: root.currentStatus.length > 0
            text: "筛选：" + root.statusLabel(root.currentStatus)
                  + " · 共 " + (reservationViewModel.statusCounts[root.currentStatus] || 0) + " 条"
            textFormat: Text.PlainText
            color: Theme.textMuted
            font.pixelSize: 12
        }
    }

    SectionCard {
        Layout.fillWidth: true
        Layout.fillHeight: true
        title: "预约记录（共 " + reservationViewModel.total + " 条）"

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Label {
                anchors.centerIn: parent
                visible: !reservationViewModel.loadingList
                         && reservationViewModel.reservations.length === 0
                text: root.currentStatus.length === 0 ? "暂无预约记录"
                                                      : "暂无「" + root.statusLabel(root.currentStatus) + "」状态的预约"
                textFormat: Text.PlainText
                color: Theme.textMuted
                font.pixelSize: 14
            }

            ListView {
                id: listView
                anchors.fill: parent
                clip: true
                spacing: 10
                model: reservationViewModel.reservations
                ScrollIndicator.vertical: ScrollIndicator {}

                delegate: Rectangle {
                    id: card
                    required property var modelData
                    readonly property bool cancelling:
                        reservationViewModel.cancellingIds.indexOf(modelData.id) >= 0
                    width: listView.width
                    height: cardBody.implicitHeight + 24
                    radius: Theme.radius
                    color: Theme.surfaceSunken
                    border.color: Theme.surfaceBorder

                    ColumnLayout {
                        id: cardBody
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: 14
                        spacing: 8

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10

                            Label {
                                text: card.modelData.equipment
                                      ? card.modelData.equipment.equipment_name : ""
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                Layout.maximumWidth: implicitWidth
                                color: Theme.textPrimary
                                font.pixelSize: 15
                                font.bold: true
                            }
                            StatusChip {
                                text: root.statusLabel(card.modelData.status)
                                tone: root.statusTone(card.modelData.status)
                            }
                            Item { Layout.fillWidth: true }
                            Label {
                                text: card.modelData.reservation_no || ""
                                textFormat: Text.PlainText
                                color: Theme.textFaint
                                font.family: "Consolas"
                                font.pixelSize: 12
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 14
                            Label {
                                text: (card.modelData.date || "") + "  "
                                      + (card.modelData.start_time || "") + " - "
                                      + (card.modelData.end_time || "")
                                textFormat: Text.PlainText
                                color: Theme.textSecondary
                                font.pixelSize: 13
                                font.bold: true
                            }
                            Label {
                                text: card.modelData.equipment && card.modelData.equipment.lab
                                      ? card.modelData.equipment.lab.lab_name : ""
                                textFormat: Text.PlainText
                                color: Theme.textMuted
                                font.pixelSize: 12
                            }
                            Label {
                                text: "申请于 " + (card.modelData.created_at || "")
                                textFormat: Text.PlainText
                                color: Theme.textFaint
                                font.pixelSize: 12
                            }
                        }

                        Label {
                            Layout.fillWidth: true
                            text: "用途：" + (card.modelData.purpose || "")
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            color: Theme.textSecondary
                            font.pixelSize: 13
                        }

                        Label {
                            Layout.fillWidth: true
                            visible: Boolean(card.modelData.cancel_reason)
                            text: "取消原因：" + (card.modelData.cancel_reason || "")
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            color: Theme.dangerForeground
                            font.pixelSize: 12
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10

                            Label {
                                Layout.fillWidth: true
                                visible: !card.modelData.cancellable
                                         && root.blockReasonLabel(card.modelData.cancel_block_reason).length > 0
                                text: root.blockReasonLabel(card.modelData.cancel_block_reason)
                                textFormat: Text.PlainText
                                color: Theme.textFaint
                                font.pixelSize: 12
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(card.modelData.cancellable)
                                text: "可在 " + (card.modelData.cancel_deadline_local
                                                || card.modelData.cancel_deadline || "") + " 前自助取消"
                                textFormat: Text.PlainText
                                color: Theme.textFaint
                                font.pixelSize: 12
                            }
                            AppButton {
                                objectName: "cancelReservationButton"
                                variant: "danger"
                                compact: true
                                visible: Boolean(card.modelData.cancellable)
                                enabled: !card.cancelling
                                text: card.cancelling ? "取消中..." : "取消预约"
                                onClicked: {
                                    cancelDialog.reservationId = card.modelData.id
                                    cancelDialog.inputText = ""
                                    cancelDialog.open()
                                }
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true

            Label {
                text: "每页 " + reservationViewModel.pageSize + " 条 · 共 "
                      + reservationViewModel.total + " 条"
                textFormat: Text.PlainText
                color: Theme.textMuted
                font.pixelSize: 12
            }

            Item { Layout.fillWidth: true }

            PaginationBar {
                page: reservationViewModel.page
                hasMore: reservationViewModel.hasMore
                busy: reservationViewModel.loadingList
                onPageRequested: function (p) { root.fetchList(p) }
            }
        }
    }

    ConfirmDialog {
        id: cancelDialog
        objectName: "cancelDialog"
        danger: true
        inputVisible: true
        inputPlaceholder: "取消原因（可选，200 字以内）"
        message: "确定取消该预约吗？取消后占用的时段将立即释放，且不可恢复。"
        property int reservationId: 0
        onConfirmed: reservationViewModel.cancelReservation(reservationId, inputText)
        onClosed: {
            inputText = ""
            reservationId = 0
        }
    }
}
