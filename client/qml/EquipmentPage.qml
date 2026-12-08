import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

// F03 设备浏览与搜索页 —— M02
// 支持实验室筛选、设备分类筛选、关键词搜索、分页与状态徽章展示，点击进入 F04 详情页。
PageShell {
    id: root

    signal openDetail(int equipmentId)

    title: "设备浏览"
    subtitle: "按实验室与分类浏览可用仪器设备，查看实时占用与可预约状态"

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

    actions: [
        AppButton {
            variant: "outlined"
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
            variant: "tonal"
            compact: true
            text: equipmentViewModel.loadingList ? "刷新中..." : "刷新"
            onClicked: {
                equipmentViewModel.loadLabs()
                root.fetchList(root.currentPage)
            }
        }
    ]

    InfoBanner {
        Layout.fillWidth: true
        visible: equipmentViewModel.message.length > 0
        message: equipmentViewModel.message
        error: equipmentViewModel.error
        onClosed: equipmentViewModel.clearMessage()
    }

    SectionCard {
        Layout.fillWidth: true

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            AppComboBox {
                id: labCombo
                Layout.preferredWidth: 220
                model: root.labOptions
                textRole: "label"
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

            TextField {
                id: keywordInput
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.fieldHeight
                maximumLength: 30
                placeholderText: "按设备名称、编号或型号搜索..."
                placeholderTextColor: Theme.textFaint
                color: Theme.inputText
                font.family: Theme.fontFamily
                font.pixelSize: 14
                selectByMouse: true
                onAccepted: {
                    root.searchKeyword = text.trim()
                    root.fetchList(1)
                }
                background: Rectangle {
                    radius: Theme.radius
                    color: Theme.surface
                    border.color: keywordInput.activeFocus ? Theme.primaryFocus : Theme.inputBorder
                    border.width: keywordInput.activeFocus ? 2 : 1
                }
            }

            AppButton {
                variant: "filled"
                text: "搜索"
                onClicked: {
                    root.searchKeyword = keywordInput.text.trim()
                    root.fetchList(1)
                }
            }
        }
    }

    SectionCard {
        Layout.fillWidth: true
        Layout.fillHeight: true
        title: "设备列表（共 " + equipmentViewModel.total + " 台）"

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Label {
                anchors.centerIn: parent
                visible: !equipmentViewModel.loadingList && equipmentViewModel.equipments.length === 0
                text: "暂无符合筛选条件的设备"
                textFormat: Text.PlainText
                color: Theme.textMuted
                font.pixelSize: 14
            }

            ListView {
                id: listView
                anchors.fill: parent
                clip: true
                spacing: 8
                model: equipmentViewModel.equipments
                ScrollIndicator.vertical: ScrollIndicator {}

                delegate: Rectangle {
                    id: rowCard
                    required property var modelData
                    width: listView.width
                    height: rowLayout.implicitHeight + 24
                    radius: Theme.radius
                    color: rowHover.hovered ? Theme.surfaceHover : Theme.surfaceSunken
                    border.color: Theme.surfaceBorder

                    HoverHandler {
                        id: rowHover
                        cursorShape: Qt.PointingHandCursor
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.openDetail(rowCard.modelData.id)
                    }

                    RowLayout {
                        id: rowLayout
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: 16
                        anchors.rightMargin: 16
                        spacing: 14

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                spacing: 8
                                Label {
                                    text: rowCard.modelData.equipment_name || ""
                                    textFormat: Text.PlainText
                                    color: Theme.textPrimary
                                    font.pixelSize: 15
                                    font.bold: true
                                }
                                StatusChip {
                                    text: root.statusLabel(rowCard.modelData.display_status)
                                    tone: root.statusTone(rowCard.modelData.display_status)
                                }
                                StatusChip {
                                    visible: Boolean(!rowCard.modelData.reservable && rowCard.modelData.suspend_reason)
                                    text: root.suspendLabel(rowCard.modelData.suspend_reason)
                                    tone: "danger"
                                }
                            }

                            RowLayout {
                                spacing: 14
                                Label {
                                    text: "编号：" + (rowCard.modelData.equipment_code || "-")
                                    textFormat: Text.PlainText
                                    color: Theme.textMuted
                                    font.pixelSize: 12
                                }
                                Label {
                                    text: "型号：" + (rowCard.modelData.model || "-")
                                    textFormat: Text.PlainText
                                    color: Theme.textMuted
                                    font.pixelSize: 12
                                }
                                Label {
                                    text: "分类：" + (rowCard.modelData.category_name || "-")
                                    textFormat: Text.PlainText
                                    color: Theme.textMuted
                                    font.pixelSize: 12
                                }
                                Label {
                                    text: "实验室：" + (rowCard.modelData.lab ? rowCard.modelData.lab.lab_name : "-")
                                    textFormat: Text.PlainText
                                    color: Theme.textMuted
                                    font.pixelSize: 12
                                }
                            }
                        }

                        AppButton {
                            variant: "outlined"
                            compact: true
                            text: "查看详情与时段"
                            onClicked: root.openDetail(rowCard.modelData.id)
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true

            Label {
                text: "每页 " + equipmentViewModel.pageSize + " 条 · 共 " + equipmentViewModel.total + " 条"
                textFormat: Text.PlainText
                color: Theme.textMuted
                font.pixelSize: 12
            }

            Item { Layout.fillWidth: true }

            PaginationBar {
                page: equipmentViewModel.page
                hasMore: equipmentViewModel.hasMore
                busy: equipmentViewModel.loadingList
                onPageRequested: function (p) { root.fetchList(p) }
            }
        }
    }
}
