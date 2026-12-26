pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F07 审批工作台（仅管理员）：待审批 / 实物待归还 / 违约记录三个标签页。
// 驳回按钮仅受 !deciding 控制；换页继续携带当前筛选条件。
PageShell {
    id: root

    property int tabIndex: 0
    property string custodyFilter: "all"
    property string violationStatusFilter: ""
    property string violationTypeFilter: ""
    property int confirmReturnId: 0

    readonly property var holdFilters: [
        { key: "all", label: "全部持有" },
        { key: "suspended", label: "暂停接单" },
        { key: "overdue", label: "逾期未还" },
        { key: "admin_pending", label: "管理员处置" },
        { key: "in_use", label: "使用中" },
    ]
    readonly property var violationStates: [
        { key: "", label: "全部状态" },
        { key: "open", label: "待处理" },
        { key: "resolved", label: "已解除" },
    ]
    readonly property var violationTypes: [
        { key: "", label: "全部类型" },
        { key: "no_show", label: "未签到" },
        { key: "late_return", label: "逾期未归还" },
    ]
    readonly property var tabModel: [
        { key: "all", label: "全部" },
        { key: "pending", label: "待审批" },
        { key: "custody", label: "实物待归还" },
        { key: "violations", label: "违约记录" },
    ]

    function roleLabel(role) {
        if (role === "teacher") return "教师"
        if (role === "admin") return "管理员"
        return "学生"
    }

    function holdLabel(reason) {
        if (reason === "overdue") return "逾期未还"
        if (reason === "admin_pending") return "管理员处置"
        return "使用中"
    }

    function holdTone(reason) {
        if (reason === "overdue") return "danger"
        if (reason === "admin_pending") return "warning"
        return "primary"
    }

    function custodyChipLabel(item) {
        if (item.overdue_minutes > 0)
            return "逾期未还 · " + item.overdue_minutes + " 分钟"
        return root.holdLabel(item.hold_reason)
    }

    function custodyChipTone(item) {
        if (item.overdue_minutes > 0)
            return "danger"
        return root.holdTone(item.hold_reason)
    }

    function blockReasonLabel(reason) {
        if (reason === "self_approval_forbidden") return "管理员本人的申请，须由其他管理员处理"
        if (reason === "approval_window_passed") return "已过可批时段"
        if (reason === "applicant_disabled") return "申请人账号已禁用"
        if (reason === "equipment_unavailable") return "设备当前不可用"
        if (reason === "equipment_suspended") return "设备实物未交回"
        return "当前不可批准"
    }

    function loadAll() {
        root.custodyFilter = "all"
        root.violationStatusFilter = ""
        root.violationTypeFilter = ""
        holdFilter.currentIndex = 0
        violationStateFilter.currentIndex = 0
        violationTypeFilter.currentIndex = 0
        approvalViewModel.loadPending(1)
        approvalViewModel.loadCustodies(1, "all")
        approvalViewModel.loadViolations(1)
    }

    Component.onCompleted: loadAll()

    title: "审批工作台"
    subtitle: "待审批裁定、实物归还确认与违约处置（待审超 2 个工作日自动提醒）"

    actions: [
        AppButton {
            variant: "secondary"
            compact: true
            text: approvalViewModel.loadingPending || approvalViewModel.loadingCustodies
                  || approvalViewModel.loadingViolations ? "刷新中..." : "刷新"
            onClicked: approvalViewModel.refresh()
        }
    ]

    InfoBanner {
        visible: approvalViewModel.message.length > 0
        message: approvalViewModel.message
        error: approvalViewModel.error
        onClosed: approvalViewModel.clearMessage()
    }

    AppTabBar {
        Layout.fillWidth: true
        tabs: root.tabModel
        counts: ({
            pending: approvalViewModel.pendingSummary.pending || 0,
            custody: approvalViewModel.custodyTotal,
            violations: approvalViewModel.violationTotal
        })
        onCurrentIndexChanged: {
            if (currentIndex < 0 || root.tabIndex === currentIndex)
                return
            root.tabIndex = currentIndex
            if (currentIndex === 0)
                root.loadAll()
            approvalBody.contentItem.contentY = 0
        }
    }

    ScrollView {
        id: approvalBody
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: availableWidth
        contentHeight: sections.height

        ColumnLayout {
            id: sections
            width: approvalBody.availableWidth
            height: root.tabIndex === 0 ? implicitHeight : approvalBody.availableHeight
            spacing: 20

            // 标签 1：待审批
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: root.tabIndex === 0 || root.tabIndex === 1
                Layout.preferredHeight: root.tabIndex === 0 ? 355 : -1
                spacing: 12

                Label {
                    visible: root.tabIndex === 0
                    text: "待审批"
                    color: Theme.textPrimary
                    font.bold: true
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Label {
                        Layout.fillWidth: true
                        text: "共 " + approvalViewModel.pendingTotal + " 条待审批 · 教师优先"
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }
                }

                SectionCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    flush: true

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        implicitHeight: 320

                        Label {
                            anchors.centerIn: parent
                            visible: !approvalViewModel.loadingPending
                                     && approvalViewModel.pendingItems.length === 0
                            text: "暂无待审批申请"
                            textFormat: Text.PlainText
                            color: Theme.textTertiary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                        }

                        ListView {
                            id: pendingList
                            anchors.fill: parent
                            clip: true
                            model: approvalViewModel.pendingItems
                            ScrollIndicator.vertical: ScrollIndicator {}

                            delegate: ListRow {
                                id: pendingRow

                                required property var modelData

                                readonly property bool deciding:
                                    approvalViewModel.decidingIds.indexOf(modelData.id) >= 0

                                width: ListView.view ? ListView.view.width : 0

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 4

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8

                                        Label {
                                            Layout.maximumWidth: 220
                                            text: pendingRow.modelData.applicant
                                                  ? pendingRow.modelData.applicant.name : ""
                                            textFormat: Text.PlainText
                                            elide: Text.ElideRight
                                            color: Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fontBody
                                            font.weight: Font.Medium
                                        }

                                        Label {
                                            text: pendingRow.modelData.applicant
                                                  ? root.roleLabel(pendingRow.modelData.applicant.role) : ""
                                            textFormat: Text.PlainText
                                            color: Theme.textTertiary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fontCaption
                                        }

                                        StatusChip {
                                            visible: Boolean(pendingRow.modelData.teacher_priority)
                                            text: "教师优先"
                                            tone: "primary"
                                        }

                                        StatusChip {
                                            visible: Boolean(pendingRow.modelData.expired)
                                            text: "已过可批时段"
                                            tone: "danger"
                                        }

                                        StatusChip {
                                            visible: !pendingRow.modelData.expired
                                                     && Boolean(pendingRow.modelData.review_overdue)
                                            text: "超 " + (pendingRow.modelData.pending_workdays || 0) + " 个工作日"
                                            tone: "warning"
                                        }

                                        Item { Layout.fillWidth: true }

                                        Label {
                                            text: (pendingRow.modelData.date || "") + "  "
                                                  + (pendingRow.modelData.start_time || "") + "–"
                                                  + (pendingRow.modelData.end_time || "")
                                            textFormat: Text.PlainText
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fontSmall
                                        }
                                    }

                                    Label {
                                        Layout.fillWidth: true
                                        text: (pendingRow.modelData.equipment
                                               ? pendingRow.modelData.equipment.equipment_name : "")
                                              + (pendingRow.modelData.equipment && pendingRow.modelData.equipment.lab
                                                 ? " · " + pendingRow.modelData.equipment.lab.lab_name : "")
                                              + (pendingRow.modelData.reservation_no
                                                 ? " · " + pendingRow.modelData.reservation_no : "")
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        color: Theme.textTertiary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontCaption
                                    }

                                    Label {
                                        Layout.fillWidth: true
                                        text: "用途：" + (pendingRow.modelData.purpose || "")
                                        textFormat: Text.PlainText
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontSmall
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8

                                        Label {
                                            text: "提交于 " + (pendingRow.modelData.created_at_local || "")
                                            textFormat: Text.PlainText
                                            color: Theme.textTertiary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fontCaption
                                        }

                                        Label {
                                            Layout.fillWidth: true
                                            visible: !pendingRow.modelData.approvable
                                            text: "不可批准："
                                                  + root.blockReasonLabel(pendingRow.modelData.approve_block_reason)
                                            textFormat: Text.PlainText
                                            elide: Text.ElideRight
                                            color: Theme.dangerFg
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fontCaption
                                        }

                                        Item {
                                            Layout.fillWidth: true
                                            visible: Boolean(pendingRow.modelData.approvable)
                                        }

                                        AppButton {
                                            objectName: "approveButton" + pendingRow.modelData.id
                                            variant: "primary"
                                            compact: true
                                            enabled: Boolean(pendingRow.modelData.approvable)
                                                     && !pendingRow.deciding
                                            text: pendingRow.deciding ? "处理中..." : "通过"
                                            onClicked: {
                                                approveDialog.reservationId = pendingRow.modelData.id
                                                approveDialog.cardLabel = pendingRow.modelData.equipment
                                                    ? pendingRow.modelData.equipment.equipment_name : ""
                                                approveDialog.inputText = ""
                                                approveDialog.open()
                                            }
                                        }

                                        AppButton {
                                            objectName: "rejectButton" + pendingRow.modelData.id
                                            variant: "danger"
                                            compact: true
                                            // 驳回仅要求填写意见，不受 approvable（窗口 / 设备 / 申请人状态）阻断。
                                            enabled: !pendingRow.deciding
                                            text: pendingRow.deciding ? "驳回中..." : "驳回"
                                            onClicked: {
                                                rejectDialog.reservationId = pendingRow.modelData.id
                                                rejectDialog.cardLabel = pendingRow.modelData.equipment
                                                    ? pendingRow.modelData.equipment.equipment_name : ""
                                                rejectDialog.inputText = ""
                                                rejectDialog.open()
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
                            total: approvalViewModel.pendingTotal
                            page: approvalViewModel.pendingPage
                            hasMore: approvalViewModel.pendingHasMore
                            busy: approvalViewModel.loadingPending
                            onPageRequested: function (p) { approvalViewModel.loadPending(p) }
                        }
                    }
                }
            }

            // 标签 2：实物待归还
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: root.tabIndex === 0 || root.tabIndex === 2
                Layout.preferredHeight: root.tabIndex === 0 ? 355 : -1
                spacing: 12

                Label {
                    visible: root.tabIndex === 0
                    text: "实物待归还"
                    color: Theme.textPrimary
                    font.bold: true
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Label {
                        text: "使用中 " + (approvalViewModel.custodyCounts.in_use || 0)
                              + " · 逾期 " + (approvalViewModel.custodyCounts.overdue || 0)
                              + " · 管理员处置 " + (approvalViewModel.custodyCounts.admin_pending || 0)
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }

                    Item { Layout.fillWidth: true }

                    AppComboBox {
                        id: holdFilter
                        objectName: "holdFilter"
                        Accessible.name: "持有类型筛选"
                        Layout.preferredWidth: 150
                        model: root.holdFilters
                        textRole: "label"
                        onActivated: function (index) {
                            root.custodyFilter = root.holdFilters[index].key
                            approvalViewModel.loadCustodies(1, root.custodyFilter)
                        }
                    }
                }

                SectionCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    flush: true

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        implicitHeight: 320

                        Label {
                            anchors.centerIn: parent
                            visible: !approvalViewModel.loadingCustodies
                                     && approvalViewModel.custodyItems.length === 0
                            text: "当前没有待归还的设备实物"
                            textFormat: Text.PlainText
                            color: Theme.textTertiary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                        }

                        ListView {
                            id: custodyList
                            anchors.fill: parent
                            clip: true
                            model: approvalViewModel.custodyItems
                            ScrollIndicator.vertical: ScrollIndicator {}

                            delegate: ListRow {
                                id: custodyRow

                                required property var modelData

                                readonly property bool confirming:
                                    approvalViewModel.confirmingIds.indexOf(modelData.reservation_id) >= 0

                                width: ListView.view ? ListView.view.width : 0

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    Label {
                                        Layout.maximumWidth: 300
                                        text: custodyRow.modelData.equipment
                                              ? custodyRow.modelData.equipment.equipment_name : ""
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontBody
                                        font.weight: Font.Medium
                                    }

                                    StatusChip {
                                        text: root.custodyChipLabel(custodyRow.modelData)
                                        tone: root.custodyChipTone(custodyRow.modelData)
                                    }

                                    Item { Layout.fillWidth: true }

                                    AppButton {
                                        objectName: "confirmReturnButton" + custodyRow.modelData.reservation_id
                                        variant: "primary"
                                        compact: true
                                        enabled: !custodyRow.confirming
                                        text: custodyRow.confirming ? "确认中..." : "确认归还"
                                        onClicked: {
                                            root.confirmReturnId = custodyRow.modelData.reservation_id
                                            returnDialog.cardLabel = custodyRow.modelData.equipment
                                                ? custodyRow.modelData.equipment.equipment_name : ""
                                            returnDialog.open()
                                        }
                                    }
                                }

                                Label {
                                    Layout.fillWidth: true
                                    text: (custodyRow.modelData.holder
                                           ? custodyRow.modelData.holder.name + "（"
                                             + custodyRow.modelData.holder.user_no + "）" : "")
                                          + " · 应还 " + (custodyRow.modelData.end_at_local
                                                          || custodyRow.modelData.end_at || "")
                                          + " · 持有自 " + (custodyRow.modelData.held_at_local
                                                           || custodyRow.modelData.held_at || "")
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: Theme.textTertiary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontSmall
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
                            total: approvalViewModel.custodyTotal
                            page: approvalViewModel.custodyPage
                            hasMore: approvalViewModel.custodyHasMore
                            busy: approvalViewModel.loadingCustodies
                            onPageRequested: function (p) {
                                approvalViewModel.loadCustodies(p, root.custodyFilter)
                            }
                        }
                    }
                }
            }

            // 标签 3：违约记录
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: root.tabIndex === 0 || root.tabIndex === 3
                Layout.preferredHeight: root.tabIndex === 0 ? 355 : -1
                spacing: 12

                Label {
                    visible: root.tabIndex === 0
                    text: "违约记录"
                    color: Theme.textPrimary
                    font.bold: true
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    AppComboBox {
                        id: violationStateFilter
                        objectName: "violationStateFilter"
                        Accessible.name: "违约状态筛选"
                        Layout.preferredWidth: 130
                        model: root.violationStates
                        textRole: "label"
                        onActivated: function (index) {
                            root.violationStatusFilter = root.violationStates[index].key
                            approvalViewModel.loadViolations(1, "", root.violationStatusFilter,
                                                             root.violationTypeFilter)
                        }
                    }

                    AppComboBox {
                        id: violationTypeFilter
                        objectName: "violationTypeFilter"
                        Accessible.name: "违约类型筛选"
                        Layout.preferredWidth: 130
                        model: root.violationTypes
                        textRole: "label"
                        onActivated: function (index) {
                            root.violationTypeFilter = root.violationTypes[index].key
                            approvalViewModel.loadViolations(1, "", root.violationStatusFilter,
                                                             root.violationTypeFilter)
                        }
                    }

                    Item { Layout.fillWidth: true }

                    Label {
                        text: "共 " + approvalViewModel.violationTotal + " 条"
                        textFormat: Text.PlainText
                        color: Theme.textTertiary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontCaption
                    }
                }

                SectionCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    flush: true

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        implicitHeight: 320

                        Label {
                            anchors.centerIn: parent
                            visible: !approvalViewModel.loadingViolations
                                     && approvalViewModel.violations.length === 0
                            text: "暂无违约记录"
                            textFormat: Text.PlainText
                            color: Theme.textTertiary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                        }

                        ListView {
                            id: violationList
                            anchors.fill: parent
                            clip: true
                            model: approvalViewModel.violations
                            ScrollIndicator.vertical: ScrollIndicator {}

                            delegate: ListRow {
                                id: violationRow

                                required property var modelData

                                readonly property bool relieving:
                                    approvalViewModel.relievingIds.indexOf(modelData.id) >= 0
                                readonly property bool open_: modelData.status === "open"

                                width: ListView.view ? ListView.view.width : 0

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    Label {
                                        Layout.maximumWidth: 260
                                        text: violationRow.modelData.applicant
                                              ? violationRow.modelData.applicant.name : ""
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontBody
                                        font.weight: Font.Medium
                                    }

                                    StatusChip {
                                        text: violationRow.modelData.violation_type === "no_show"
                                              ? "未签到" : "逾期未归还"
                                        tone: "danger"
                                    }

                                    StatusChip {
                                        text: violationRow.open_ ? "待处理" : "已解除"
                                        tone: violationRow.open_ ? "warning" : "neutral"
                                    }

                                    Item { Layout.fillWidth: true }

                                    Label {
                                        text: "发生 " + (violationRow.modelData.occurred_at_local
                                                        || violationRow.modelData.occurred_at || "")
                                        textFormat: Text.PlainText
                                        color: Theme.textTertiary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontCaption
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    Label {
                                        Layout.fillWidth: true
                                        text: (violationRow.modelData.equipment
                                               ? violationRow.modelData.equipment.equipment_name : "")
                                              + (violationRow.modelData.reservation_no
                                                 ? " · " + violationRow.modelData.reservation_no : "")
                                              + (violationRow.modelData.status === "resolved"
                                                 ? " · 解除：" + (violationRow.modelData.resolver_name || "")
                                                   + (violationRow.modelData.resolved_at_local
                                                      ? " 于 " + violationRow.modelData.resolved_at_local : "")
                                                   + (violationRow.modelData.resolution_note
                                                      ? " · " + violationRow.modelData.resolution_note : "")
                                                 : "")
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        color: Theme.textTertiary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontSmall
                                    }

                                    AppButton {
                                        objectName: "relieveButton" + violationRow.modelData.id
                                        variant: "secondary"
                                        compact: true
                                        visible: violationRow.open_
                                        enabled: !violationRow.relieving
                                        text: violationRow.relieving ? "解除中..." : "解除冻结"
                                        onClicked: {
                                            relieveDialog.violationId = violationRow.modelData.id
                                            relieveDialog.cardLabel = violationRow.modelData.applicant
                                                ? violationRow.modelData.applicant.name : ""
                                            relieveDialog.inputText = ""
                                            relieveDialog.open()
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
                            total: approvalViewModel.violationTotal
                            page: approvalViewModel.violationPage
                            hasMore: approvalViewModel.violationHasMore
                            busy: approvalViewModel.loadingViolations
                            onPageRequested: function (p) {
                                approvalViewModel.loadViolations(p, "", root.violationStatusFilter,
                                                                 root.violationTypeFilter)
                            }
                        }
                    }
                }
            }
        }
    }

    ConfirmDialog {
        id: approveDialog
        objectName: "approveDialog"
        title: "通过预约申请"
        inputVisible: true
        inputMaxLength: 200
        inputPlaceholder: "审批意见（可选，200 字以内）"
        property int reservationId: 0
        property string cardLabel: ""
        message: "确定通过「" + cardLabel + "」的预约申请吗？通过后申请人在签到窗口内可签到取用设备。"
        onConfirmed: approvalViewModel.decide(reservationId, "approve", inputText)
        onClosed: {
            inputText = ""
            reservationId = 0
        }
    }

    ConfirmDialog {
        id: rejectDialog
        objectName: "rejectDialog"
        title: "驳回预约申请"
        danger: true
        inputVisible: true
        inputRequired: true
        inputMaxLength: 200
        inputPlaceholder: "驳回意见（必填，200 字以内）"
        property int reservationId: 0
        property string cardLabel: ""
        message: "确定驳回「" + cardLabel + "」的预约申请吗？驳回后占用时段将立即释放，意见将通知申请人。"
        onConfirmed: approvalViewModel.decide(reservationId, "reject", inputText)
        onClosed: {
            inputText = ""
            reservationId = 0
        }
    }

    ConfirmDialog {
        id: relieveDialog
        objectName: "relieveDialog"
        title: "解除违约冻结"
        danger: true
        inputVisible: true
        inputRequired: true
        inputMaxLength: 200
        inputPlaceholder: "解除理由（必填，200 字以内）"
        property int violationId: 0
        property string cardLabel: ""
        message: "确定解除「" + cardLabel + "」当前的违约冻结吗？账号冻结将立即清除，违约记录保留留痕。"
        onConfirmed: approvalViewModel.relieve(violationId, inputText)
        onClosed: {
            inputText = ""
            violationId = 0
        }
    }

    // 确认归还含两个输入（实际归还时间可选 + 设备状况必填），本页自绘。
    Dialog {
        id: returnDialog
        objectName: "returnDialog"
        anchors.centerIn: parent
        width: 480
        modal: true
        padding: 0
        header: null
        footer: null
        topPadding: 0

        property string cardLabel: ""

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
                    text: "确认实物归还"
                    textFormat: Text.PlainText
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSection
                    font.bold: true
                }

                Label {
                    Layout.fillWidth: true
                    text: "确认「" + returnDialog.cardLabel + "」已实际交回。确认后设备恢复接收新预约；"
                          + "若预约已违约，违约记录将继续保留。"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    lineHeight: Theme.lineHeightBody
                }

                Label {
                    Layout.topMargin: 4
                    text: "实际归还时间（可选）"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }

                AppTextField {
                    id: receivedAtField
                    objectName: "receivedAtField"
                    Layout.fillWidth: true
                    placeholderText: "留空默认当前时间，如 2026-12-10T14:30:00+08:00"
                    Accessible.name: "实际归还时间"
                }

                Label {
                    Layout.topMargin: 4
                    text: "设备状况说明（必填，100 字以内）"
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSmall
                }

                AppTextField {
                    id: noteField
                    objectName: "returnNoteField"
                    Layout.fillWidth: true
                    maximumLength: 100
                    placeholderText: "如：外观完好，配件齐全"
                    Accessible.name: "设备状况说明"
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignRight
                Layout.margins: 24
                Layout.topMargin: 0
                spacing: 8

                AppButton {
                    variant: "secondary"
                    text: "取消"
                    onClicked: returnDialog.reject()
                }

                AppButton {
                    objectName: "confirmReturnSubmit"
                    variant: "primary"
                    text: "确认归还"
                    enabled: noteField.text.trim().length > 0
                    onClicked: {
                        // accept() 会立即触发 onClosed 清零 confirmReturnId，先取局部变量再提交。
                        var reservationId = root.confirmReturnId
                        var receivedAt = receivedAtField.text
                        var note = noteField.text
                        returnDialog.accept()
                        approvalViewModel.confirmReturn(reservationId, receivedAt, note)
                    }
                }
            }
        }

        onClosed: {
            receivedAtField.text = ""
            noteField.text = ""
            root.confirmReturnId = 0
        }
    }
}
