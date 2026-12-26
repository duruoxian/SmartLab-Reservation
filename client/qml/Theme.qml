pragma Singleton
import QtQuick

// 智约客户端统一视觉令牌：极简浅色管理后台。
// 业务 QML 不得再写颜色字面量、渐变或阴影，统一引用本单例。
QtObject {
    // 画布与表面
    readonly property color canvas: "#F3F6FB"
    readonly property color brandPanel: "#152B62"
    readonly property color brandPanelEnd: "#234685"
    readonly property color brandMuted: "#CFDAF5"
    readonly property color surface: "#FFFFFF"
    readonly property color surfaceMuted: "#F9FAFB"
    readonly property color surfaceHover: "#F3F4F6"
    readonly property color surfacePressed: "#E5E7EB"
    readonly property color sidebar: "#FFFFFF"
    readonly property color transparent: "transparent"

    // 边框与分隔线
    readonly property color border: "#E5E7EB"
    readonly property color borderStrong: "#D1D5DB"
    readonly property color divider: "#F0F1F3"

    // 文字（四档层级）
    readonly property color textPrimary: "#111827"
    readonly property color textSecondary: "#4B5563"
    readonly property color textTertiary: "#6B7280"
    readonly property color textDisabled: "#9CA3AF"
    readonly property color textOnPrimary: "#FFFFFF"

    // 品牌主色
    readonly property color primary: "#2563EB"
    readonly property color primaryHover: "#1D4ED8"
    readonly property color primaryPressed: "#1E40AF"
    readonly property color primarySoft: "#EFF4FF"
    readonly property color primarySoftHover: "#DBE7FE"
    readonly property color primaryBorder: "#BFD4FE"
    readonly property color focusRing: "#93B4FD"

    // 语义色
    readonly property color successFg: "#15803D"
    readonly property color successBg: "#F0FDF4"
    readonly property color successBorder: "#BBF7D0"
    readonly property color successDot: "#22C55E"
    readonly property color warningFg: "#B45309"
    readonly property color warningBg: "#FFFBEB"
    readonly property color warningBorder: "#FDE68A"
    readonly property color warningDot: "#F59E0B"
    readonly property color dangerFg: "#B91C1C"
    readonly property color dangerBg: "#FEF2F2"
    readonly property color dangerBorder: "#FECACA"
    readonly property color dangerDot: "#EF4444"
    readonly property color dangerSolid: "#DC2626"
    readonly property color dangerSolidHover: "#B91C1C"
    readonly property color neutralFg: "#4B5563"
    readonly property color neutralBg: "#F3F4F6"
    readonly property color neutralDot: "#9CA3AF"
    readonly property color scrim: "#66111827"

    // 字体
    readonly property string fontFamily: "Microsoft YaHei UI"
    readonly property string fontMono: "Consolas"
    readonly property int fontDisplay: 24
    readonly property int fontPageTitle: 20
    readonly property int fontSection: 15
    readonly property int fontBody: 14
    readonly property int fontSmall: 13
    readonly property int fontCaption: 12
    readonly property int fontMicro: 11
    readonly property real lineHeightBody: 1.45

    // 间距（4 / 8 体系）
    readonly property int space1: 4
    readonly property int space2: 8
    readonly property int space3: 12
    readonly property int space4: 16
    readonly property int space5: 20
    readonly property int space6: 24
    readonly property int space8: 32

    // 圆角
    readonly property int radiusSm: 4
    readonly property int radiusMd: 6
    readonly property int radiusLg: 8
    readonly property int radiusXl: 10

    // 尺寸
    readonly property int controlHeight: 36
    readonly property int controlHeightSm: 30
    readonly property int rowMinHeight: 56
    readonly property int tableHeaderHeight: 36
    readonly property int navItemHeight: 36
    readonly property int sidebarWidth: 220
    readonly property int contentMaxWidth: 1200
    readonly property int dialogWidth: 420

    function tint(base, alpha) {
        return Qt.rgba(base.r, base.g, base.b, alpha)
    }
}
