"""M04 全局业务裁定常量（对应业务流建模 D-01～D-12 的落地方案）。

时间量一律为秒；冻结截止沿用 t_user.frozen_until 的 Unix 秒口径。
扫描开关与扫描间隔经环境变量注入，测试进程在导入本模块前设置 SMARTLAB_SCHEDULER=0。
"""

import os

# 签到窗口：开始前 15 分钟开放、开始后 15 分钟关闭（±15min）。
CHECKIN_GRACE_SECONDS = 900
# 正常归还宽限：结束时刻后 30 分钟内仍可自助归还，逾期判定时点为 end_at + 30min。
LATE_RETURN_GRACE_SECONDS = 1800
# 违约冻结：每累计 3 次违约冻结未来 30 天申请资格（重跑不重复计数、不延长）。
FREEZE_THRESHOLD = 3
FREEZE_SECONDS = 30 * 86400
# 超时扫描：默认每 5 分钟一轮；SMARTLAB_SCHEDULER=0 时随应用停启后台调度。
SCAN_INTERVAL_SECONDS = int(os.getenv("SMARTLAB_SCAN_INTERVAL", "300"))
SCAN_ENABLED = os.getenv("SMARTLAB_SCHEDULER", "1") != "0"
# 审批时效按业务所在时区的“工作日”衡量。
APP_TIME_ZONE = "Asia/Shanghai"
# 待审批超过 2 个工作日标记 review_overdue（提醒口径，不阻断审批）。
REVIEW_OVERDUE_WORKDAYS = 2
# M05 消息通知：开始前 2 小时提醒；投递循环默认 30 秒；租约 120 秒，失败退避 60·2^(n-1) 秒，上限 1800 秒。
REMINDER_LEAD_SECONDS = 2 * 3600
NOTIFY_INTERVAL_SECONDS = int(os.getenv("SMARTLAB_NOTIFY_INTERVAL", "30"))
NOTIFY_BATCH_LIMIT = 200
NOTIFY_MAX_ATTEMPTS = 5
NOTIFY_LEASE_SECONDS = 120
NOTIFY_BACKOFF_BASE_SECONDS = 60
NOTIFY_BACKOFF_MAX_SECONDS = 1800
