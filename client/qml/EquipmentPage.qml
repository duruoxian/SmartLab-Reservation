pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F03 设备浏览：无框筛选栏 + 单张 flush 表格卡片 + 分页条。
PageShell {
    id: root

    signal openDetail(int equipmentId)

    property int selectedLabId: 0
    property string selectedCategory: ""
    property string searchKeyword: ""
    property int currentPage: 1
    property int pageSize: 10

    readonly property var labOptions: {
        var list = [{ id: 0, label: "全部实验室" }]
        var labs = equipmentViewModel.labs || []
        for (var i = 0; i < labs.length; ++i) {
            list.push({
                id: labs[i].id,
                label: labs[i].lab_name + " (" + labs[i].equipment_count + ")"
            })
        }
        return list
    }

    readonly property var categoryOptions: {
        var list = [{ code: "", name: "全部分类" }]
        var cats = equipmentViewModel.categories || []
        for (var i = 0; i < cats.length; ++i)
            list.push({ code: cats[i].code, name: cats[i].name })
        return list
    }

    onLabOptionsChanged: {
        var target = 0
        for (var i = 0; i < labOptions.length; ++i) {
            if (labOptions[i].id === selectedLabId) {
                target = i
                break
            }
        }
        if (labCombo.currentIndex !== target)
            labCombo.currentIndex = target
    }

    onCategoryOptionsChanged: {
        var target = 0
        for (var i = 0; i < categoryOptions.length; ++i) {
            if (categoryOptions[i].code === selectedCategory) {
                target = i
                break
            }
        }
        if (categoryCombo.currentIndex !== target)
            categoryCombo.currentIndex = target
    }

    function statusLabel(status) {
        switch (status) {
        case "idle": return "空闲"
        case "reserved": return "已预约"
        case "in_use": return "使用中"
        case "maintenance": return "维护中"
        case "disabled": return "已停用"
        default: return status || "未知"
        }
    }

    function statusTone(status) {
        switch (status) {
        case "idle": return "success"
        case "reserved": return "primary"
        case "in_use": return "warning"
        case "maintenance": return "danger"
        case "disabled": return "neutral"
        default: return "neutral"
        }
    }

    function suspendLabel(reason) {
        if (reason === "overdue") return "逾期未还 · 暂停预约"
        if (reason === "admin_pending") return "待管理员核验 · 暂停预约"
        return "暂停预约"
    }

    function fetchList(page) {
        root.currentPage = page
        equipmentViewModel.loadEquipments(
            root.selectedLabId,
            root.selectedCategory,
            root.searchKeyword,
            page,
            root.pageSize
        )
    }

    Component.onCompleted: {
        equipmentViewModel.loadLabs()
        fetchList(1)
    }

    title: "设备浏览"
    subtitle: "按实验室与分类浏览可用仪器设备，查看实时占用与可预约状态"

    actions: [
        AppButton {
            variant: "ghost"
            compact: true
            text: "重置筛选"
            onClicked: {
                labCombo.currentIndex = 0
                categoryCombo.currentIndex = 0
                keywordInput.text = ""
                root.selectedLabId = 0
                root.selectedCategory = ""
                root.searchKeyword = ""
                root.fetchList(1)
            }
        },
        AppButton {
            variant: "secondary"
            compact: true
            text: equipmentViewModel.loadingList ? "刷新中..." : "刷新"
            onClicked: {
                equipmentViewModel.loadLabs()
                root.fetchList(root.currentPage)
            }
        }
    ]

    InfoBanner {
        visible: equipmentViewModel.message.length > 0
        message: equipmentViewModel.message
        error: equipmentViewModel.error
        onClosed: equipmentViewModel.clearMessage()
    }

    FilterBar {
        Layout.fillWidth: true

        AppComboBox {
            id: labCombo
            Layout.preferredWidth: 200
            model: root.labOptions
            textRole: "label"
            Accessible.name: "实验室筛选"
            onModelChanged: {
                var idx = 0
                for (var i = 0; i < root.labOptions.length; ++i) {
                    if (root.labOptions[i].id === root.selectedLabId) {
                        idx = i
                        break
                    }
                }
                if (currentIndex !== idx)
                    currentIndex = idx
            }
            onActivated: function (index) {
                if (index >= 0 && index < root.labOptions.length) {
                    root.selectedLabId = root.labOptions[index].id
                    root.fetchList(1)
                }
            }
        }

        AppComboBox {
            id: categoryCombo
            Layout.preferredWidth: 160
            model: root.categoryOptions
            textRole: "name"
            Accessible.name: "设备分类筛选"
            onModelChanged: {
                var idx = 0
                for (var i = 0; i < root.categoryOptions.length; ++i) {
                    if (root.categoryOptions[i].code === root.selectedCategory) {
                        idx = i
                        break
                    }
                }
                if (currentIndex !== idx)
                    currentIndex = idx
            }
            onActivated: function (index) {
                if (index >= 0 && index < root.categoryOptions.length) {
                    root.selectedCategory = root.categoryOptions[index].code
                    root.fetchList(1)
                }
            }
        }

        AppTextField {
            id: keywordInput
            Layout.fillWidth: true
            Layout.maximumWidth: 360
            maximumLength: 30
            placeholderText: "按设备名称、编号或型号搜索…"
            Accessible.name: "设备搜索关键词"
            onAccepted: {
                root.searchKeyword = text.trim()
                root.fetchList(1)
            }
        }

        AppButton {
            variant: "primary"
            text: "搜索"
            onClicked: {
                root.searchKeyword = keywordInput.text.trim()
                root.fetchList(1)
            }
        }

        Item { Layout.fillWidth: true }
    }

    SectionCard {
        Layout.fillWidth: true
        Layout.fillHeight: true
        flush: true
        title: "设备列表"
        subtitle: "共 " + equipmentViewModel.total + " 台设备"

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
                    text: "设备"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 120
                    text: "分类"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 160
                    text: "实验室"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 120
                    text: "状态"
                    textFormat: Text.PlainText
                    color: Theme.textTertiary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                }
                Label {
                    Layout.preferredWidth: 72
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
                visible: !equipmentViewModel.loadingList && equipmentViewModel.equipments.length === 0
                text: "暂无符合筛选条件的设备"
                textFormat: Text.PlainText
                color: Theme.textTertiary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
            }

            ListView {
                id: equipmentList
                anchors.fill: parent
                clip: true
                model: equipmentViewModel.equipments
                ScrollIndicator.vertical: ScrollIndicator {}

                delegate: Item {
                    id: equipmentRow

                    required property var modelData

                    width: ListView.view ? ListView.view.width : 0
                    height: Math.max(Theme.rowMinHeight, rowContent.implicitHeight + 20)

                    Rectangle {
                        anchors.fill: parent
                        color: rowPointer.containsMouse ? Theme.surfaceMuted : Theme.transparent
                    }

                    MouseArea {
                        id: rowPointer
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.openDetail(equipmentRow.modelData.id)
                    }

                    RowLayout {
                        id: rowContent
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: 16
                        anchors.rightMargin: 16
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 16

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2

                            Label {
                                Layout.fillWidth: true
                                text: equipmentRow.modelData.equipment_name || ""
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.Medium
                            }

                            Label {
                                Layout.fillWidth: true
                                text: (equipmentRow.modelData.equipment_code || "-")
                                      + " · " + (equipmentRow.modelData.model || "-")
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.textTertiary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }
                        }

                        Label {
                            Layout.preferredWidth: 120
                            text: equipmentRow.modelData.category_name || "-"
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSmall
                        }

                        Label {
                            Layout.preferredWidth: 160
                            text: equipmentRow.modelData.lab ? equipmentRow.modelData.lab.lab_name : "-"
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSmall
                        }

                        ColumnLayout {
                            Layout.preferredWidth: 120
                            spacing: 2

                            StatusChip {
                                dot: true
                                text: root.statusLabel(equipmentRow.modelData.display_status)
                                tone: root.statusTone(equipmentRow.modelData.display_status)
                            }

                            Label {
                                Layout.fillWidth: true
                                visible: Boolean(!equipmentRow.modelData.reservable
                                                 && equipmentRow.modelData.suspend_reason)
                                text: root.suspendLabel(equipmentRow.modelData.suspend_reason)
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                color: Theme.dangerFg
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontCaption
                            }
                        }

                        AppButton {
                            Layout.preferredWidth: 72
                            variant: "ghost"
                            compact: true
                            text: "详情 ›"
                            onClicked: root.openDetail(equipmentRow.modelData.id)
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
                total: equipmentViewModel.total
                page: equipmentViewModel.page
                hasMore: equipmentViewModel.hasMore
                busy: equipmentViewModel.loadingList
                onPageRequested: function (p) { root.fetchList(p) }
            }
        }
    }
}
