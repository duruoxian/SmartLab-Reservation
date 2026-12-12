pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F06 我的预约：状态标签栏（含计数）+ 扁平列表行 + 签到 / 归还 / 取消入口。
// 保留 cancellable / can_check_in / can_return 与 actingIds 的既有行为。
PageShell {
    id: root

    property string currentStatus: ""

    readonly property int pageSize: 10
    readonly property bool frozen: viewModel.loggedIn && Boolean(viewModel.user.booking_frozen)
    readonly property var tabModel: [
        { key: "", countKey: "all", label: "全部" },
        { key: "pending", label: "待审批" },
        { key: "approved", label: "已批准" },
        { key: "rejected", label: "已驳回" },
        { key: "in_use", label: "使用中" },
        { key: "completed", label: "已完成" },
        { key: "cancelled", label: "已取消" },
        { key: "violated", label: "已违约" },
    ]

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

    function violationLabel(type) {
        if (type === "no_show") return "违约 · 未签到"
        if (type === "late_return") return "违约 · 逾期未归还"
        return ""
    }

    function fetchList(page) {
        reservationViewModel.loadMyReservations(page, root.currentStatus)
    }

    Component.onCompleted: {
        viewModel.refreshProfile()
        root.fetchList(1)
    }

    title: "我的预约"
    subtitle: "本人预约记录、状态跟踪、签到归还与自助取消（距开始 2 小时以上）"

    actions: [
        AppButton {
            variant: "secondary"
            compact: true
            text: reservationViewModel.loadingList ? "刷新中..." : "刷新"
            onClicked: {
                viewModel.refreshProfile()
                root.fetchList(reservationViewModel.page)
            }
        }
    ]

    InfoBanner {
        visible: root.frozen
        tone: "danger"
        closable: false
        message: "账号预约功能已被冻结"
              + (viewModel.user.frozen_until
                 ? "（解冻时间：" + Qt.formatDateTime(new Date(viewModel.user.frozen_until * 1000),
                                                      "yyyy-MM-dd hh:mm") + "）"
                 : "")
              + "，期间无法提交新预约；已批准预约仍可签到与归还，如有疑问请联系管理员。"
    }

    InfoBanner {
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
        function onCheckedIn(reservationId) {
            checkinDialog.close()
            viewModel.refreshProfile()
        }
        function onReturned(reservationId) {
            returnDialog.close()
            viewModel.refreshProfile()
        }
    }

    AppTabBar {
        Layout.fillWidth: true
        tabs: root.tabModel
        counts: reservationViewModel.statusCounts
        onCurrentIndexChanged: {
            var entry = root.tabModel[currentIndex]
            if (entry === undefined)
                return
            if (root.currentStatus !== entry.key) {
                root.currentStatus = entry.key
                root.fetchList(1)
            }
        }
    }

    SectionCard {
        Layout.fillWidth: true
        Layout.fillHeight: true
        flush: true
        title: "预约记录"
        subtitle: "共 " + reservationViewModel.total + " 条"

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: 320

            Label {
                anchors.centerIn: parent
                visible: !reservationViewModel.loadingList
                         && reservationViewModel.reservations.length === 0
                text: root.currentStatus.length === 0
                      ? "暂无预约记录"
                      : "暂无「" + root.statusLabel(root.currentStatus) + "」状态的预约"
                textFormat: Text.PlainText
                color: Theme.textTertiary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
            }

            ListView {
                id: reservationList
                anchors.fill: parent
                clip: true
                model: reservationViewModel.reservations
                ScrollIndicator.vertical: ScrollIndicator {}

                delegate: ListRow {
                    id: reservationRow

                    required property var modelData

                    readonly property bool acting:
                        reservationViewModel.actingIds.indexOf(modelData.id) >= 0

                    width: ListView.view ? ListView.view.width : 0

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 16

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8

                                Label {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 80
                                    text: reservationRow.modelData.equipment
                                          ? reservationRow.modelData.equipment.equipment_name : ""
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    font.weight: Font.Medium
                                }

                                StatusChip {
                                    text: root.statusLabel(reservationRow.modelData.status)
                                    tone: root.statusTone(reservationRow.modelData.status)
                                }

                                StatusChip {
                                    visible: root.violationLabel(reservationRow.modelData.violation_type).length > 0
                                    text: root.violationLabel(reservationRow.modelData.violation_type)
                                          + (reservationRow.modelData.violation_status === "open"
                                             ? " · 待处理" : "")
                                    tone: "danger"
                                }

                                Label {
                                    text: reservationRow.modelData.reservation_no || ""
                                    textFormat: Text.PlainText
                                    color: Theme.textTertiary
                                    font.family: Theme.fontMono
                                    font.pixelSize: Theme.fontCaption
                                }
                            }

                            Label {
                                Layout.fillWidth: true
                                text: (reservationRow.modelData.date || "") + "  "
                                      + (reservationRow.modelData.start_time || "") + "–"
                                      + (reservationRow.modelData.end_time || "")
                                      + (reservationRow.modelData.equipment
                                         && reservationRow.modelData.equipment.lab
                                         ? " · " + reservationRow.modelData.equipment.lab.lab_name : "")
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontSmall
                            }

                            Label {
                                Layout.fillWidth: true
                                text: "用途：" + (reservationRow.modelData.purpose || "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontSmall
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(reservationRow.modelData.approval_decision)
                                text: "审批"
                                      + (reservationRow.modelData.approval_decision === "approve"
                                         ? "通过" : "驳回")
                                      + (reservationRow.modelData.approval_opinion
                                         ? "：" + reservationRow.modelData.approval_opinion : "")
                                      + (reservationRow.modelData.decided_at_local
                                         ? "（" + reservationRow.modelData.decided_at_local + "）" : "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: reservationRow.modelData.custody_hold_reason === "overdue"
                                text: "设备已逾期未交回：请在管理员处办理归还，设备当前暂停接收新预约。"
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.dangerFg
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(reservationRow.modelData.returned_at)
                                text: "归还记录：" + (reservationRow.modelData.returned_at_local
                                                     || reservationRow.modelData.returned_at)
                                      + (reservationRow.modelData.return_note
                                         ? " · 设备状况：" + reservationRow.modelData.return_note : "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(reservationRow.modelData.cancel_reason)
                                text: "取消原因：" + (reservationRow.modelData.cancel_reason || "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.dangerFg
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(reservationRow.modelData.can_check_in)
                                text: "可签到时段：" + (reservationRow.modelData.checkin_opens_at_local || "")
                                      + " ~ " + (reservationRow.modelData.checkin_deadline_local || "")
                                      + "，开始后 15 分钟内未签到将记违约"
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                text: "申请于 " + (reservationRow.modelData.created_at_local
                                                  || reservationRow.modelData.created_at || "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: !reservationRow.modelData.cancellable
                                         && !reservationRow.modelData.can_check_in
                                         && !reservationRow.modelData.can_return
                                         && root.blockReasonLabel(
                                                reservationRow.modelData.cancel_block_reason).length > 0
                                text: root.blockReasonLabel(reservationRow.modelData.cancel_block_reason)
                                textFormat: Text.PlainText
                                color: Theme.textDisabled
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(reservationRow.modelData.cancellable)
                                text: "可在 " + (reservationRow.modelData.cancel_deadline_local
                                                || reservationRow.modelData.cancel_deadline || "")
                                      + " 前自助取消"
                                textFormat: Text.PlainText
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }
                        }

                        ColumnLayout {
                            id: actionsColumn
                            Layout.alignment: Qt.AlignTop | Qt.AlignRight
                            Layout.preferredWidth: 112
                            spacing: 6

                            AppButton {
                                objectName: "checkinButton" + reservationRow.modelData.id
                                Layout.fillWidth: true
                                variant: "primary"
                                compact: true
                                visible: Boolean(reservationRow.modelData.can_check_in)
                                enabled: !reservationRow.acting
                                text: reservationRow.acting ? "处理中..." : "签到"
                                onClicked: {
                                    checkinDialog.reservationId = reservationRow.modelData.id
                                    checkinDialog.cardLabel = reservationRow.modelData.equipment
                                        ? reservationRow.modelData.equipment.equipment_name : ""
                                    checkinDialog.open()
                                }
                            }

                            AppButton {
                                objectName: "returnButton" + reservationRow.modelData.id
                                Layout.fillWidth: true
                                variant: "secondary"
                                compact: true
                                visible: Boolean(reservationRow.modelData.can_return)
                                enabled: !reservationRow.acting
                                text: reservationRow.acting ? "处理中..." : "归还设备"
                                onClicked: {
                                    returnDialog.reservationId = reservationRow.modelData.id
                                    returnDialog.cardLabel = reservationRow.modelData.equipment
                                        ? reservationRow.modelData.equipment.equipment_name : ""
                                    returnDialog.inputText = ""
                                    returnDialog.open()
                                }
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(reservationRow.modelData.can_return)
                                text: "归还截止 " + (reservationRow.modelData.return_deadline_local
                                                    || reservationRow.modelData.return_deadline || "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                horizontalAlignment: Text.AlignRight
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontMicro
                            }

                            AppButton {
                                objectName: "cancelReservationButton"
                                Layout.fillWidth: true
                                variant: "danger"
                                compact: true
                                visible: Boolean(reservationRow.modelData.cancellable)
                                enabled: !reservationRow.acting
                                text: reservationRow.acting ? "取消中..." : "取消预约"
                                onClicked: {
                                    cancelDialog.reservationId = reservationRow.modelData.id
                                    cancelDialog.inputText = ""
                                    cancelDialog.open()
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
                total: reservationViewModel.total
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
        title: "取消预约"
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

    ConfirmDialog {
        id: checkinDialog
        objectName: "checkinDialog"
        title: "确认签到"
        property int reservationId: 0
        property string cardLabel: ""
        message: "确定为「" + cardLabel + "」签到吗？签到后设备实物交由您保管，请在预约结束前归还。"
        onConfirmed: reservationViewModel.checkIn(reservationId)
        onClosed: {
            reservationId = 0
            cardLabel = ""
        }
    }

    ConfirmDialog {
        id: returnDialog
        objectName: "returnDialog"
        title: "归还设备"
        inputVisible: true
        inputRequired: true
        inputMaxLength: 100
        inputPlaceholder: "设备状况说明（必填，100 字以内）"
        property int reservationId: 0
        property string cardLabel: ""
        message: "确定归还「" + cardLabel + "」吗？归还后占用的时段与设备将一并释放。"
        onConfirmed: reservationViewModel.returnReservation(reservationId, inputText)
        onClosed: {
            inputText = ""
            reservationId = 0
        }
    }
}
