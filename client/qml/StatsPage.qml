pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtCharts
import SmartLab.ui

PageShell {
    id: page
    title: "统计报表"
    property var report: null
    property var labOptions: [{id:0, lab_name:"全部实验室"}]
    property var categoryOptions: [{code:"", name:"全部类型"}]
    property string message: ""
    property bool failed: false
    property int queryNumber: 0
    readonly property var labels: ["有效预约量", "设备使用率", "违约率", "审批通过率", "教学预留台次", "教学领用台次"]
    readonly property var keys: ["reservations", "utilization", "violation_rate", "approval_rate",
                                 "teaching_minimum", "teaching_collected"]
    readonly property var rateKeys: ["utilization", "violation_rate", "approval_rate"]

    property bool readyForQueries: false
    property int chartRevision: 0
    readonly property string filterKey: JSON.stringify([fromDay.text, toDay.text, grain.currentIndex,
                                                       lab.currentValue || 0, category.currentValue || "", equipment.text])
    onFilterKeyChanged: {
        if (readyForQueries)
            invalidateReport()
    }

    function invalidateReport() {
        ++queryNumber
        report = null
        draw()
        failed = false
        message = ""
    }

    function query() {
        invalidateReport()
        const serial = queryNumber
        if (!fromDay.valid || !toDay.valid || fromDay.text > toDay.text) {
            failed = true
            message = "请输入有效日期，并确认开始日期不晚于结束日期。"
            return
        }
        let args = "start=" + encodeURIComponent(fromDay.text) + "&end=" + encodeURIComponent(toDay.text)
                 + "&grain=" + ["day", "week", "month"][grain.currentIndex]
        const labId = lab.currentValue
        const categoryCode = category.currentValue
        if (labId)
            args += "&lab_id=" + encodeURIComponent(labId)
        if (categoryCode)
            args += "&category=" + encodeURIComponent(categoryCode)
        if (equipment.text)
            args += "&equipment_id=" + encodeURIComponent(equipment.text)
        workspaceApi.request(page, "GET", "/api/stats?" + args, {}, function(ok, data, info) {
            if (serial !== page.queryNumber)
                return
            page.failed = !ok
            page.message = ok ? "" : info
            page.report = ok ? data : null
            page.draw()
        })
    }
    function value(value, key) {
        if (value === null || value === undefined)
            return "—"
        return rateKeys.includes(key) ? (value * 100).toFixed(2) + "%" : String(value)
    }
    function draw() {
        ++chartRevision
        chart.removeAllSeries()
        if (!report)
            return
        const rows = report.items
        const key = keys[indicator.currentIndex]
        if (chartKind.currentIndex === 2) {
            const pie = chart.createSeries(ChartView.SeriesTypePie, "审批结果")
            const total = report.totals
            if (total.approved > 0)
                pie.append("批准 " + total.approved, total.approved)
            if (total.applications > total.approved)
                pie.append("其他 " + (total.applications - total.approved), total.applications - total.approved)
            return
        }
        const line = chartKind.currentIndex === 1
        chartX.categories = rows.map(x => x.period)
        chartX.labelsAngle = rows.length > 8 ? -60 : 0
        chartX.labelsVisible = rows.length <= 24
        const multiplier = rateKeys.includes(key) ? 100 : 1
        const values = rows.map(x => x[key] === null ? null : Number(x[key]) * multiplier)
        chartY.min = 0
        const maximum = Math.max(1, ...values.filter(x => x !== null))
        const isRate = rateKeys.includes(key)
        chartY.max = isRate ? Math.max(5, Math.ceil(maximum / 5) * 5) : Math.ceil(maximum)
        chartY.tickCount = isRate ? 6 : Math.min(6, Math.max(2, chartY.max + 1))
        chartY.labelFormat = isRate ? "%.1f" : "%.0f"
        chartY.titleText = isRate ? "%" : "台次 / 条"
        if (!line) {
            const bars = chart.createSeries(ChartView.SeriesTypeBar, labels[indicator.currentIndex], chartX, chartY)
            bars.append(labels[indicator.currentIndex], values.map(x => x ?? 0))
        } else {
            let series = null
            for (let i = 0; i < values.length; ++i) {
                if (values[i] === null) {
                    series = null
                } else {
                    if (series === null) {
                        series = chart.createSeries(ChartView.SeriesTypeLine, labels[indicator.currentIndex], chartX, chartY)
                        series.pointsVisible = true
                    }
                    series.append(i, values[i])
                }
            }
        }
    }
    Component.onCompleted: {
        readyForQueries = true
        query()
        workspaceApi.request(page, "GET", "/api/labs", {}, function(ok, data) {
            if (ok) {
                page.labOptions = [{id:0, lab_name:"全部实验室"}].concat(data.items)
                page.categoryOptions = [{code:"", name:"全部类型"}].concat(data.categories)
            }
        })
    }

    FileDialog {
        id: csvDialog
        property int serial: -1
        title: "保存当前报表 CSV"
        fileMode: FileDialog.SaveFile
        nameFilters: ["CSV 文件 (*.csv)"]
        defaultSuffix: "csv"
        onAccepted: {
            if (!page.report || serial !== page.queryNumber)
                return
            page.failed = !workspaceApi.saveCsv(selectedFile, page.report.csv)
            page.message = page.failed ? "CSV 保存失败" : "CSV 已保存"
        }
    }
    FileDialog {
        id: pngDialog
        property int revision: -1
        title: "保存图表 PNG"
        fileMode: FileDialog.SaveFile
        nameFilters: ["PNG 图片 (*.png)"]
        defaultSuffix: "png"
        onAccepted: {
            if (!page.report || revision !== page.chartRevision)
                return
            const capturedRevision = revision
            const path = workspaceApi.localPath(selectedFile)
            const started = chart.grabToImage(function(result) {
                if (!page.report || capturedRevision !== page.chartRevision)
                    return
                page.failed = !result || !result.saveToFile(path)
                page.message = page.failed ? "图表保存失败" : "图表已保存"
            })
            if (!started) {
                page.failed = true
                page.message = "图表保存失败"
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        DateInput {
            id: fromDay
            Layout.fillWidth: true
            label: "报表开始日期"
            optional: false
            text: Qt.formatDate(new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate() - 6, 12), "yyyy-MM-dd")
            onAccepted: page.query()
        }
        DateInput {
            id: toDay
            Layout.fillWidth: true
            label: "报表结束日期"
            optional: false
            text: Qt.formatDate(new Date(), "yyyy-MM-dd")
            onAccepted: page.query()
        }
        ComboBox { id: grain; model: ["按日", "按周", "按月"]; Accessible.name: "统计周期" }
        AppButton { variant: "primary"; text: "查询"; onClicked: page.query() }
    }
    RowLayout {
        Layout.fillWidth: true
        ComboBox {
            id: lab
            Layout.fillWidth: true
            model: page.labOptions
            textRole: "lab_name"
            valueRole: "id"
            Accessible.name: "实验室"
        }
        ComboBox {
            id: category
            Layout.fillWidth: true
            model: page.categoryOptions
            textRole: "name"
            valueRole: "code"
            Accessible.name: "设备类型"
        }
        AppTextField {
            id: equipment
            Layout.fillWidth: true
            placeholderText: "设备 ID（选填）"
            Accessible.name: "设备 ID"
            onAccepted: page.query()
        }
    }
    InfoBanner {
        Layout.fillWidth: true
        visible: page.message !== ""
        message: page.message
        error: page.failed
        onClosed: page.message = ""
    }
    GridLayout {
        Layout.fillWidth: true
        columns: 3
        Repeater {
            model: page.keys
            delegate: Rectangle {
                id: metric
                required property int index
                required property string modelData
                Layout.fillWidth: true
                Layout.preferredHeight: 54
                radius: Theme.radiusMd
                color: Theme.surface
                border.color: Theme.border
                ColumnLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.topMargin: 6
                    anchors.bottomMargin: 5
                    spacing: 0
                    Label {
                        text: page.labels[metric.index]
                        font.pixelSize: Theme.fontCaption
                        color: Theme.textSecondary
                    }
                    Label {
                        text: page.value(page.report?.totals?.[metric.modelData], metric.modelData)
                        color: Theme.textPrimary
                        font.pixelSize: Theme.fontSection
                        font.bold: true
                    }
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ComboBox { id: chartKind; model: ["柱状图", "折线图", "审批饼图"]; onActivated: page.draw() }
        ComboBox { id: indicator; model: page.labels; enabled: chartKind.currentIndex !== 2; onActivated: page.draw() }
        Item { Layout.fillWidth: true }
        AppButton {
            text: "导出 CSV"
            enabled: page.report !== null
            onClicked: {
                csvDialog.serial = page.queryNumber
                csvDialog.open()
            }
        }
        AppButton {
            text: "导出 PNG"
            enabled: page.report !== null
            onClicked: {
                pngDialog.revision = page.chartRevision
                pngDialog.open()
            }
        }
    }
    ChartView {
        id: chart
        title: chartKind.currentIndex === 2 ? "审批结果" : page.labels[indicator.currentIndex]
        Layout.fillWidth: true
        Layout.fillHeight: true
        legend.visible: chartKind.currentIndex === 2
        antialiasing: true
        margins.top: 0
        margins.bottom: 0
        BarCategoryAxis { id: chartX }
        ValueAxis { id: chartY }
    }
    Label {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        text: page.report ? page.report.service_basis + "  数据时点 " + page.report.snapshot : ""
    }
}
