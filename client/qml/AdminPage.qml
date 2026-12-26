pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import SmartLab.ui

PageShell {
    id: page
    title: "后台管理"
    property string prefix: "/api/admin/management/"
    property var rows: []
    property var categories: []
    property string message: ""
    property bool failed: false
    property int currentPage: 1
    readonly property var keys: ["equipment", "labs", "users", "operations"]

    property int queryNumber: 0

    function request(method, endpoint, values, callback, serial) {
        workspaceApi.request(page, method, page.prefix + endpoint, values, function(ok, data, info) {
            // Only list requests carry a serial; saves must always finish.
            if (serial !== undefined && serial !== page.queryNumber)
                return
            if (!ok) {
                page.failed = true
                const details = data?.errors || data?.fields || []
                page.message = info + (details.length
                    ? "\n" + details.map(x => (x.row ? "第 " + x.row + " 行 " : "") + (x.message || x.field)).join("\n")
                    : "")
                return
            }
            if (callback)
                callback(data)
        })
    }

    function refresh(targetPage) {
        const serial = ++queryNumber
        const requestedPage = targetPage === undefined ? currentPage : targetPage
        if (failed) {
            failed = false
            message = ""
        }
        const activeTab = tabs.currentIndex
        const keyword = search.text.trim()
        let endpoint = keys[activeTab] + "?page=" + requestedPage
        if (activeTab === 0 || activeTab === 2)
            endpoint += "&keyword=" + encodeURIComponent(keyword)
        if (activeTab === 2 && roles.currentIndex > 0)
            endpoint += "&role=" + roles.currentText
        if (activeTab === 3) {
            if (!since.valid || !until.valid || (since.text && until.text && since.text > until.text)) {
                page.failed = true
                page.message = "请输入有效日期，并确认开始日期不晚于结束日期。"
                return
            }
            if (keyword)
                endpoint += "&action=" + encodeURIComponent(keyword)
            if (actor.text)
                endpoint += "&actor_id=" + encodeURIComponent(actor.text)
            if (since.text)
                endpoint += "&since=" + Math.floor(new Date(since.text + "T00:00:00").getTime() / 1000)
            if (until.text)
                endpoint += "&until=" + Math.floor(new Date(until.parse(until.text).getFullYear(), until.parse(until.text).getMonth(), until.parse(until.text).getDate() + 1).getTime() / 1000)
        }
        request("GET", endpoint, {}, function(data) {
            page.currentPage = requestedPage
            page.rows = data
        }, serial)
    }

    function saved(data) {
        failed = false
        message = data.imported ? "已导入 " + data.imported + " 台设备" : "操作已完成"
        refresh()
    }

    function editEquipment(row) {
        const item = row || {}
        form.edit(row ? "编辑设备" : "新增设备", [
            {key:"equipment_code", label:"设备编号", value:item.equipment_code},
            {key:"equipment_name", label:"设备名称", value:item.equipment_name},
            {key:"lab_id", label:"实验室 ID", value:item.lab_id},
            {key:"category_code", label:"设备类型代码", value:item.category_code},
            {key:"model", label:"型号", value:item.model},
            {key:"status", label:"状态", value:item.status || "active"},
            {key:"specifications", label:"规格", value:item.specifications},
            {key:"usage_note", label:"使用说明", value:item.usage_note},
            {key:"safety_note", label:"安全说明", value:item.safety_note}
        ], function(values) {
            values.lab_id = Number(values.lab_id)
            if (row && values.status === "disabled" && row.status !== "disabled")
                page.confirm("停用设备后将关闭个人申请入口，确认停用？", "PUT", "equipment/" + row.id, values)
            else
                page.request(row ? "PUT" : "POST", row ? "equipment/" + row.id : "equipment", values, page.saved)
        }, "状态可填 active、maintenance 或 disabled。类型代码可在设备浏览查看。"
            + (page.categories.length ? "\n当前类型：" + page.categories.map(x => x.code + " " + x.name).join("、") : ""))
    }

    function editLab(row) {
        const item = row || {}
        form.edit(row ? "编辑实验室" : "新增实验室", [
            {key:"lab_code", label:"实验室编号", value:item.lab_code},
            {key:"lab_name", label:"实验室名称", value:item.lab_name},
            {key:"location", label:"地点", value:item.location},
            {key:"time_zone", label:"时区", value:item.time_zone || "Asia/Shanghai"},
            {key:"is_active", label:"开放状态（1 启用 / 0 停用）", value:item.is_active === false ? 0 : 1},
            {key:"hours", label:"调整开放时间，每行填 星期,开始,结束", multiline:true,
             placeholder:"1,08:00,18:00"}
        ], function(values) {
            values.is_active = values.is_active !== "0"
            if (values.hours) {
                values.open_hours = values.hours.split("\n").filter(x => x.trim()).map(function(line) {
                    const source = line.split(",").map(x => x.trim())
                    return {weekday: Number(source[0]), opens_at: source[1], closes_at: source[2]}
                })
            }
            delete values.hours
            if (row && row.is_active && !values.is_active)
                page.confirm("确认停用此实验室？", "PUT", "labs/" + row.id, values)
            else
                page.request(row ? "PUT" : "POST", row ? "labs/" + row.id : "labs", values, page.saved)
        }, row ? "当前开放时间：" + row.open_hours.map(x => x.weekday + " " + x.opens_at + "–" + x.closes_at).join("、")
               + "。留空沿用现有时段。" : "留空时采用周一到周五 08:00–18:00。")
    }

    function confirm(prompt, method, path, data) {
        confirmation.message = prompt
        confirmation.action = function() { page.request(method, path, data, page.saved) }
        confirmation.open()
    }

    Component.onCompleted: {
        workspaceApi.request(page, "GET", "/api/labs", {}, function(ok, data) {
            if (ok)
                page.categories = data.categories || []
        })
        refresh()
    }

    WorkspaceForm { id: form }
    ConfirmDialog {
        id: confirmation
        property var action
        danger: true
        onConfirmed: if (action) action()
    }
    FileDialog {
        id: excel
        title: "选择设备导入工作簿"
        nameFilters: ["Excel 工作簿 (*.xlsx)"]
        onAccepted: {
            const content = workspaceApi.readWorkbook(selectedFile)
            if (content)
                page.request("POST", "equipment/import", {content: content}, page.saved)
            else {
                page.failed = true
                page.message = "文件无法读取。请选择不超过 2 MB 的 .xlsx 工作簿。"
            }
        }
    }

    TabBar {
        id: tabs
        Layout.fillWidth: true
        onCurrentIndexChanged: {
            ++page.queryNumber
            page.currentPage = 1
            page.rows = []
            search.text = ""
            page.message = ""
            if (page.visible)
                page.refresh()
        }
        TabButton { text: "设备台账" }
        TabButton { text: "实验室" }
        TabButton { text: "账号启停" }
        TabButton { text: "操作日志" }
    }

    RowLayout {
        Layout.fillWidth: true
        AppTextField {
            id: search
            Layout.fillWidth: true
            visible: tabs.currentIndex !== 1
            placeholderText: tabs.currentIndex === 3 ? "操作代码" : "搜索编号或名称"
            onAccepted: page.refresh(1)
        }
        ComboBox { id: roles; visible: tabs.currentIndex === 2; model: ["全部角色","student","teacher","admin"] }
        AppTextField { id: actor; visible: tabs.currentIndex === 3; Layout.preferredWidth: 110; placeholderText: "操作人 ID" }
        DateInput { id: since; visible: tabs.currentIndex === 3; label: "日志开始日期"; placeholderText: "开始日期" }
        DateInput { id: until; visible: tabs.currentIndex === 3; label: "日志结束日期"; placeholderText: "结束日期" }
        AppButton { text: "查询"; onClicked: page.refresh(1) }
        AppButton {
            visible: tabs.currentIndex < 2
            variant: "primary"
            text: tabs.currentIndex === 0 ? "新增设备" : "新增实验室"
            onClicked: tabs.currentIndex === 0 ? page.editEquipment(null) : page.editLab(null)
        }
        AppButton { visible: tabs.currentIndex === 0; text: "Excel 导入"; onClicked: excel.open() }
    }
    Label {
        visible: tabs.currentIndex === 0
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: "Excel 首行依次填写 equipment_code、equipment_name、lab_id、category_code、model。"
    }
    InfoBanner {
        visible: page.message !== ""
        Layout.fillWidth: true
        message: page.message
        error: page.failed
        onClosed: page.message = ""
    }

    ListView {
        id: results
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 4
        clip: true
        model: page.rows
        ScrollBar.vertical: ScrollBar {}
        delegate: RowLayout {
            id: item
            required property var modelData
            width: results.width - 12
            readonly property var row: modelData
            Label {
                Layout.fillWidth: true
                leftPadding: 8
                topPadding: 8
                bottomPadding: 8
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                text: {
                    const r = item.row
                    switch (tabs.currentIndex) {
                    case 0: return "#" + r.id + "  " + r.equipment_code + "  " + r.equipment_name
                                   + "  /  实验室 #" + r.lab_id + "  /  " + r.category_code + "  /  "
                                   + (r.archived_at ? "已归档" : ({active:"启用",maintenance:"维修",disabled:"停用"})[r.status])
                    case 1: return "#" + r.id + "  " + r.lab_code + "  " + r.lab_name + "  /  " + r.location
                                   + (r.is_active ? "  /  启用" : "  /  停用")
                    case 2: return "#" + r.id + "  " + r.user_no + "  " + r.name + "  /  " + r.role + "  /  " + r.status
                    default: return new Date(r.created_at * 1000).toLocaleString()
                             + "  /  操作人 #" + (r.actor_id ?? "系统") + "  /  " + r.action + "  /  " + r.result
                             + "  /  " + (r.target_type || "") + " " + (r.target_id || r.target_user_id || "")
                             + (r.detail ? "  /  " + r.detail : "")
                    }
                }
            }
            AppButton {
                visible: tabs.currentIndex === 1 || (tabs.currentIndex === 0 && !item.row.archived_at)
                text: "编辑"
                onClicked: tabs.currentIndex === 0 ? page.editEquipment(item.row) : page.editLab(item.row)
            }
            AppButton {
                visible: tabs.currentIndex === 0 && !item.row.archived_at
                text: "归档"
                onClicked: page.confirm("确认归档 " + item.row.equipment_name + "？",
                                        "DELETE", "equipment/" + item.row.id, {})
            }
            AppButton {
                visible: tabs.currentIndex === 2 && item.row.id !== viewModel.user.id
                text: item.row.status === "启用" ? "禁用" : "启用"
                onClicked: page.confirm(item.row.status === "启用" ? "禁用后会撤销会话并取消未签到预约，确认禁用？" : "确认启用该账号？",
                                        "PUT", "users/" + item.row.id + "/status", {enabled: item.row.status !== "启用"})
            }
        }
    }
    Label { visible: page.rows.length === 0; text: "暂无匹配记录" }
    RowLayout {
        visible: tabs.currentIndex !== 1
        AppButton { text: "上一页"; enabled: page.currentPage > 1; onClicked: page.refresh(page.currentPage - 1) }
        Label { text: "第 " + page.currentPage + " 页" }
        AppButton { text: "下一页"; enabled: page.rows.length === 50; onClicked: page.refresh(page.currentPage + 1) }
    }
}
