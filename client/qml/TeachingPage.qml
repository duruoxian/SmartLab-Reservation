pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

PageShell {
    id: page
    title: "教学资源"
    readonly property bool admin: viewModel.user.role === "admin"
    readonly property var statusNames: ({pending:"待审", approved:"已通过", rejected:"已驳回", deferred:"暂缓协调"})
    property var assignments: []
    property var terms: []
    property var plans: []
    property var records: []
    property var labs: []
    property var categories: []
    property string message: ""
    property bool failed: false

    function call(method, path, values, callback, onError) {
        workspaceApi.request(page, method, "/api/teaching/" + path, values, function(ok, data, info) {
            if (ok) {
                if (callback)
                    callback(data)
            } else {
                page.failed = true
                page.message = info + (data?.fields?.length ? "：" + data.fields.map(x => x.field).join("、") : "")
                if (onError)
                    onError(page.message)
            }
        })
    }
    function refresh() {
        call("GET", "assignments", {}, function(items) { page.assignments = items })
        call("GET", "plans", {}, function(items) {
            page.plans = items
            let flat = []
            for (const plan of items) {
                flat.push({kind:"plan", plan:plan})
                for (const session of plan.sessions) {
                    flat.push({kind:"session", plan:plan, session:session})
                    for (const change of session.changes)
                        flat.push({kind:"change", session:session, change:change})
                    for (const loan of session.loans)
                        flat.push({kind:"loan", session:session, loan:loan})
                }
            }
            page.records = flat
        })
        if (admin)
            call("GET", "terms", {}, function(items) { page.terms = items })
    }
    function result(data) {
        failed = false
        message = statusNames[data.status] || "操作已完成"
        if (data.opinion)
            message += "。 " + data.opinion
        if (data.checks?.length)
            message += "。 " + data.checks.map(x => "课次 #" + x.session_id + " 可供 " + x.available
                        + " 台，缺 " + x.shortage + " 台，冲突 " + x.conflicts + " 条").join("；")
        if (data.check)
            message += "。 " + checkText(data.check) + "。已取消 " + (data.cancelled || 0) + " 条"
        refresh()
    }
    function checkText(check) {
        return "可供 " + check.available + " 台，最低 " + check.minimum + " 台，缺 "
            + check.shortage + " 台，未签到冲突 " + check.conflicts + " 条，保护领用 " + check.protected + " 台"
    }
    function period(row, labId) {
        const id = labId ?? row.lab_id
        const zone = page.labs.find(item => item.id === id)?.time_zone
        if (!zone)
            return "—"
        const start = workspaceApi.localDateTime(row.start_at, zone)
        const end = workspaceApi.localDateTime(row.end_at, zone)
        if (!start || !end)
            return "—"
        return start + "–" + (start.slice(0, 10) === end.slice(0, 10) ? end.slice(11) : end)
    }
    function createTerm() {
        form.edit("建立学期", [{key:"name", label:"学期名称"},
            {key:"starts_on", label:"开始日期", kind:"date"}, {key:"ends_on", label:"结束日期", kind:"date"}],
            function(data) { page.call("POST", "terms", data, page.result) })
    }
    function assign() {
        const hint = terms.map(x => "#" + x.id + " " + x.name).join("、")
        form.edit("核对任课", [{key:"term_id", label:"学期 ID"}, {key:"course", label:"课程名称"},
            {key:"teacher_id", label:"任课教师 ID（后台管理 → 账号启停）"}], function(data) {
                data.term_id = Number(data.term_id)
                data.teacher_id = Number(data.teacher_id)
                page.call("POST", "assignments", data, page.result)
            }, hint)
    }
    function batchEdit(plan) {
        const existing = plan ? plan.sessions.map(x =>
            [x.lab_id, x.category_code, x.start_at, x.end_at, x.minimum].join(",")).join("\n") : ""
        const choices = assignments.map(x => "#" + x.id + " " + x.course).join("、")
        const locations = labs.map(x => "#" + x.id + " " + x.lab_name + " (" + x.time_zone + ")").join("、")
        const codes = categories.map(x => x.code + " " + x.name).join("、")
        form.edit(plan ? "协调后重新申报" : "申报学期课次",
            [{key:"assignment_id", label:"本人任课 ID", value:plan?.assignment_id},
             {key:"lines", label:"每行填写 实验室ID,类型代码,开始,结束,最低台数", value:existing, multiline:true,
              placeholder:"1,embedded,2027-01-06T14:00:00+08:00,2027-01-06T16:00:00+08:00,20"}],
            function(data) {
                const sessions = data.lines.split("\n").filter(x => x.trim()).map(function(line) {
                    const x = line.split(",").map(y => y.trim())
                    return {lab_id:Number(x[0]), category_code:x[1], start_at:x[2], end_at:x[3], minimum:Number(x[4])}
                })
                page.call(plan ? "PUT" : "POST", plan ? "plans/" + plan.id : "plans",
                          {assignment_id:Number(data.assignment_id), sessions:sessions}, page.result)
            }, "时间须带时区偏移，如 +08:00。\n任课：" + choices + "\n实验室：" + locations + "\n类型：" + codes)
    }
    function review(kind, key, approve) {
        const heading = (approve ? "确认" : "驳回") + (kind === "plans" ? "教学计划" : "调课")
        form.edit(heading, [{key:"opinion", label:approve ? "审核意见（选填）" : "驳回原因", multiline:true}],
                  function(data) {
                      page.call("PUT", kind + "/" + key + "/review",
                                {decision:approve ? "approve" : "reject", opinion:data.opinion}, page.result)
                  }, kind === "changes" && approve ? "确认时复算容量。通过后将免责取消冲突且未签到的个人预约并通知本人。" : "")
    }
    function planEdit(plan) {
        planEditor.begin(plan)
    }
    function move(session) {
        const zone = page.labs.find(item => item.id === session.lab_id)?.time_zone || "Asia/Shanghai"
        const start = workspaceApi.localDateTime(session.start_at, zone)
        const end = workspaceApi.localDateTime(session.end_at, zone)
        form.edit("预览调课", [{key:"date", label:"新上课日期", kind:"date", value:start.slice(0,10)},
            {key:"start_time", label:"开始时间 HH:mm", value:start.slice(11)},
            {key:"end_time", label:"结束时间 HH:mm", value:end.slice(11)}, {key:"reason", label:"调课原因"}], function(data) {
                const change = {start_at:workspaceApi.isoDateTime(data.date, data.start_time, zone),
                                end_at:workspaceApi.isoDateTime(data.date, data.end_time, zone), reason:data.reason}
                if (!change.start_at || !change.end_at || change.start_at >= change.end_at || !change.reason) {
                    page.failed = true
                    page.message = "请填写调课原因，并确认结束时间晚于开始时间。"
                    return
                }
                page.call("POST", "sessions/" + session.id + "/change-preview", change, function(check) {
                    confirmMove.message = page.checkText(check) + "。是否提交管理员审核？"
                    confirmMove.submit = function() {
                        page.call("POST", "sessions/" + session.id + "/changes", change, page.result)
                    }
                    confirmMove.open()
                })
            }, "起止时间使用实验室时区 " + zone + "。")
    }
    function handoff(session, returning) {
        const fields = [{key:"ids", label:"设备 ID（用逗号分隔）",
                         value:returning ? session.loans.filter(x => !x.returned_at).map(x => x.equipment_id).join(",") : ""}]
        if (returning) {
            fields.push({key:"condition", label:"设备状况", value:"正常"})
            fields.push({key:"needs_review", label:"须管理员核查（1 是 / 0 否）", value:"0"})
        }
        form.edit(returning ? "统一归还" : "统一领用", fields, function(data) {
            const values = {equipment_ids:data.ids.split(/[,，\s]+/).filter(x => x).map(Number)}
            if (returning) {
                values.condition = data.condition
                values.needs_review = data.needs_review === "1"
            }
            page.call("POST", "sessions/" + session.id + (returning ? "/return" : "/collect"), values, page.result)
        }, returning ? "" : "设备 ID 可在对应实验室和类型的设备详情中查看。")
    }

    Component.onCompleted: {
        workspaceApi.request(page, "GET", "/api/labs", {}, function(ok, data) {
            if (ok) {
                page.labs = data.items || []
                page.categories = data.categories || []
            }
        })
        refresh()
    }
    WorkspaceForm { id: form }
    TeachingPlanDialog {
        id: planEditor
        assignments: page.assignments
        labs: page.labs
        categories: page.categories
        onSubmitted: function(values, plan) {
            page.call(plan ? "PUT" : "POST", plan ? "plans/" + plan.id : "plans", values, function(data) {
                planEditor.close()
                page.result(data)
            }, function(info) {
                planEditor.errorText = info
            })
        }
    }
    ConfirmDialog {
        id: confirmMove
        property var submit
        confirmText: "提交调课"
        onConfirmed: if (submit) submit()
    }
    RowLayout {
        Layout.fillWidth: true
        AppButton { text: "刷新"; onClicked: page.refresh() }
        AppButton { visible: page.admin; text: "建立学期"; onClicked: page.createTerm() }
        AppButton { visible: page.admin; text: "核对任课"; enabled: page.terms.length > 0; onClicked: page.assign() }
        AppButton {
            visible: !page.admin
            text: "申报整学期课次"
            enabled: page.assignments.length > 0
            variant: "primary"
            onClicked: page.planEdit(null)
        }
        AppButton {
            visible: !page.admin
            enabled: page.assignments.length > 0
            text: "粘贴多节课次"
            onClicked: page.batchEdit(null)
        }
        Item { Layout.fillWidth: true }
    }
    InfoBanner {
        Layout.fillWidth: true
        visible: page.message !== ""
        message: page.message
        error: page.failed
        onClosed: page.message = ""
    }
    TabBar {
        id: tabs
        Layout.fillWidth: true
        TabButton { text: "全部" }
        TabButton { text: "教学计划" }
        TabButton { text: "任课清单" }
    }
    ListView {
        id: table
        clip: true
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 6
        ScrollBar.vertical: ScrollBar {}
        model: {
            if (tabs.currentIndex === 1)
                return page.records
            if (tabs.currentIndex === 2)
                return page.assignments
            let rows = []
            if (page.records.length > 0)
                rows.push({kind: "heading", title: "教学计划"}, ...page.records)
            if (page.assignments.length > 0)
                rows.push({kind: "heading", title: "任课清单"}, ...page.assignments)
            return rows
        }
        onModelChanged: positionViewAtBeginning()
        delegate: RowLayout {
            id: row
            required property var modelData
            readonly property var entry: modelData
            readonly property string kind: entry.kind || "assignment"
            readonly property var plan: entry.plan || {}
            readonly property var session: entry.session || {}
            readonly property var change: entry.change || {}
            readonly property var loan: entry.loan || {}
            width: table.width - 12
            Label {
                Layout.fillWidth: true
                leftPadding: row.kind === "plan" || row.kind === "assignment" ? 4 : 22
                topPadding: 7
                bottomPadding: 7
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                font.bold: row.kind === "plan" || row.kind === "heading"
                text: {
                    switch (row.kind) {
                    case "heading": return row.entry.title
                    case "plan": return "#" + row.plan.id + "  " + row.plan.course + "  ·  " + row.plan.teacher
                                        + "  ·  " + page.statusNames[row.plan.status]
                                        + (row.plan.opinion ? "\n" + row.plan.opinion : "")
                    case "session": return "课次 #" + row.session.id + "  " + page.period(row.session)
                                           + "  ·  实验室 #" + row.session.lab_id + " / " + row.session.category_code
                                           + "  ·  保底 " + row.session.minimum + " 台"
                    case "change": return "调课 #" + row.change.id + "  " + page.period(row.change, row.session.lab_id)
                                          + "  ·  " + page.statusNames[row.change.status] + "  ·  " + row.change.reason
                                          + (row.change.opinion ? "\n" + row.change.opinion : "")
                    case "loan": return row.loan.code + "  ·  "
                                        + (row.loan.returned_at ? "已归还 / " + row.loan.condition : "待归还")
                                        + (row.loan.needs_review ? " / 待核查" : "")
                    default: return "#" + row.entry.id + "  " + row.entry.term + "  ·  " + row.entry.course
                                    + "  ·  " + row.entry.teacher + " (#" + row.entry.teacher_id + ")"
                    }
                }
            }
            AppButton {
                visible: page.admin && ((row.kind === "plan" && ["pending","deferred"].includes(row.plan.status))
                         || (row.kind === "change" && ["pending","deferred"].includes(row.change.status)))
                text: "批准"
                onClicked: page.review(row.kind === "plan" ? "plans" : "changes",
                                       row.kind === "plan" ? row.plan.id : row.change.id, true)
            }
            AppButton {
                visible: page.admin && ((row.kind === "plan" && ["pending","deferred"].includes(row.plan.status))
                         || (row.kind === "change" && ["pending","deferred"].includes(row.change.status)))
                text: "驳回"
                onClicked: page.review(row.kind === "plan" ? "plans" : "changes",
                                       row.kind === "plan" ? row.plan.id : row.change.id, false)
            }
            AppButton {
                visible: !page.admin && row.kind === "plan" && ["deferred","rejected"].includes(row.plan.status)
                text: "重新申报"
                onClicked: page.planEdit(row.plan)
            }
            AppButton {
                visible: !page.admin && row.kind === "session" && row.plan.status === "approved"
                text: "调课"
                onClicked: page.move(row.session)
            }
            AppButton {
                visible: !page.admin && row.kind === "session" && row.plan.status === "approved"
                text: "领用"
                onClicked: page.handoff(row.session, false)
            }
            AppButton {
                visible: !page.admin && row.kind === "session" && row.plan.status === "approved"
                         && row.session.loans.some(x => !x.returned_at)
                text: "归还"
                onClicked: page.handoff(row.session, true)
            }
            AppButton {
                visible: page.admin && row.kind === "loan" && row.loan.needs_review === true
                text: "确认已核查"
                onClicked: page.call("PUT", "sessions/" + row.session.id + "/loans/" + row.loan.id + "/verify", {}, page.result)
            }
        }
    }
    Label { visible: table.count === 0; text: "暂无记录" }
}
