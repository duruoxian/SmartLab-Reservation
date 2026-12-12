import QtQuick
import SmartLab.ui

// F09 后台管理（规划中，仅管理员）。
PageShell {
    title: "后台管理"
    subtitle: "设备台账、实验室管理、账号启停与操作日志"
    badge: "规划中"

    EmptyState {
        title: "后台管理即将开放"
        description: "设备与实验室台账、账号启停、字典维护与操作日志将在后续版本接入。"
        note: "用户查询与角色调整已在「角色管理」中提供。"
    }
}
