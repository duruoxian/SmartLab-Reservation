import QtQuick
import SmartLab.ui

// F10 统计报表（规划中，仅管理员）。
PageShell {
    title: "统计报表"
    subtitle: "使用率、预约量、违约率与审批通过率"
    badge: "规划中"

    EmptyState {
        title: "统计报表即将开放"
        description: "按日期、实验室、类别与设备维度筛选的图表和明细将在后续版本接入。"
        note: "该模块仍在规划中，当前版本不提供统计图表。"
    }
}
