import QtQuick
import QtQuick.Layouts
import SmartLab.ui

// 筛选栏：一行容器，子项间距 8、高 36，自身不带卡片。
RowLayout {
    id: root

    spacing: Theme.space2
    implicitHeight: Theme.controlHeight
}
