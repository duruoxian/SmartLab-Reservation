"""领域词汇常量：与 t_dict 种子及 SQL CHECK 约束保持一致（Python 3.10 兼容，使用 (str, Enum)）。"""

from enum import Enum


class AccountStatus(str, Enum):
    ENABLED = "启用"
    DISABLED = "禁用"


class EquipmentStatus(str, Enum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    DISABLED = "disabled"


class CustodyHoldReason(str, Enum):
    IN_USE = "in_use"
    OVERDUE = "overdue"
    ADMIN_PENDING = "admin_pending"


class DisplayStatus(str, Enum):
    IDLE = "idle"
    RESERVED = "reserved"
    IN_USE = "in_use"
    MAINTENANCE = "maintenance"
    DISABLED = "disabled"


class SlotState(str, Enum):
    AVAILABLE = "available"
    OCCUPIED = "occupied"
    SUSPENDED = "suspended"
    PAST = "past"
    OUT_OF_WINDOW = "out_of_window"


class DictType(str, Enum):
    ROLE = "role"
    VIOLATION_TYPE = "violation_type"
    EQUIPMENT_CATEGORY = "equipment_category"


class ReservationStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    IN_USE = "in_use"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    VIOLATED = "violated"


class NotificationEventType(str, Enum):
    RESERVATION_CREATED = "reservation_created"
    RESERVATION_CANCELLED = "reservation_cancelled"
    RESERVATION_APPROVED = "reservation_approved"
    RESERVATION_REJECTED = "reservation_rejected"
    RESERVATION_REMINDER = "reservation_reminder"
    RESERVATION_NO_SHOW = "reservation_no_show"
    RESERVATION_LATE_RETURN = "reservation_late_return"
    ACCOUNT_FROZEN = "account_frozen"
    ACCOUNT_UNFROZEN = "account_unfrozen"
    CUSTODY_RELEASED = "custody_released"
    SYSTEM_ANNOUNCEMENT = "system_announcement"
    TEACHING_FEEDBACK = "teaching_feedback"
    APPROVAL_OVERDUE = "approval_overdue"


class NotificationCategory(str, Enum):
    RESERVATION = "reservation"
    VIOLATION = "violation"
    CUSTODY = "custody"
    ANNOUNCEMENT = "announcement"


EVENT_CATEGORY: dict[str, str] = {
    NotificationEventType.RESERVATION_CREATED.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.RESERVATION_CANCELLED.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.RESERVATION_APPROVED.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.RESERVATION_REJECTED.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.RESERVATION_REMINDER.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.RESERVATION_NO_SHOW.value: NotificationCategory.VIOLATION.value,
    NotificationEventType.RESERVATION_LATE_RETURN.value: NotificationCategory.VIOLATION.value,
    NotificationEventType.ACCOUNT_FROZEN.value: NotificationCategory.VIOLATION.value,
    NotificationEventType.ACCOUNT_UNFROZEN.value: NotificationCategory.VIOLATION.value,
    NotificationEventType.CUSTODY_RELEASED.value: NotificationCategory.CUSTODY.value,
    NotificationEventType.APPROVAL_OVERDUE.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.TEACHING_FEEDBACK.value: NotificationCategory.RESERVATION.value,
    NotificationEventType.SYSTEM_ANNOUNCEMENT.value: NotificationCategory.ANNOUNCEMENT.value,
}

CATEGORY_EVENTS: dict[str, tuple[str, ...]] = {
    category.value: tuple(event for event, value in EVENT_CATEGORY.items() if value == category.value)
    for category in NotificationCategory
}


class ApprovalDecision(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


class ViolationType(str, Enum):
    NO_SHOW = "no_show"
    LATE_RETURN = "late_return"


class ViolationStatus(str, Enum):
    OPEN = "open"
    RESOLVED = "resolved"


class NotificationEventStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    FAILED = "failed"


class ReasonCode(str, Enum):
    """错误响应 data.reason 中的机器可读原因码。"""

    ACCOUNT_DISABLED = "account_disabled"
    ACCOUNT_FROZEN = "account_frozen"
    EQUIPMENT_NOT_FOUND = "equipment_not_found"
    EQUIPMENT_UNAVAILABLE = "equipment_unavailable"
    EQUIPMENT_SUSPENDED = "equipment_suspended"
    OUTSIDE_BOOKING_WINDOW = "outside_booking_window"
    INVALID_DATE = "invalid_date"
    INVALID_LOCAL_TIME = "invalid_local_time"
    INVALID_TIME_RANGE = "invalid_time_range"
    UNSUPPORTED_TIME_ZONE = "unsupported_time_zone"
    OUTSIDE_OPEN_HOURS = "outside_open_hours"
    ACTIVE_LIMIT_EXCEEDED = "active_limit_exceeded"
    USER_SLOT_CONFLICT = "user_slot_conflict"
    EQUIPMENT_SLOT_CONFLICT = "equipment_slot_conflict"
    REQUEST_KEY_CONFLICT = "request_key_conflict"
    RESERVATION_BUSY = "reservation_busy"
    RESERVATION_NOT_FOUND = "reservation_not_found"
    STATUS_NOT_CANCELLABLE = "status_not_cancellable"
    CANCEL_DEADLINE_PASSED = "cancel_deadline_passed"
    DAYS_OUT_OF_RANGE = "days_out_of_range"
    INVALID_FROM_DATE = "invalid_from_date"
    # M04 审批。
    SELF_APPROVAL_FORBIDDEN = "self_approval_forbidden"
    APPROVAL_WINDOW_PASSED = "approval_window_passed"
    STATUS_CHANGED = "status_changed"
    OPINION_REQUIRED = "opinion_required"
    APPLICANT_DISABLED = "applicant_disabled"
    # M04 签到与归还。
    STATUS_NOT_CHECKINABLE = "status_not_checkinable"
    CHECKIN_NOT_OPEN = "checkin_not_open"
    CHECKIN_WINDOW_CLOSED = "checkin_window_closed"
    EQUIPMENT_IN_CUSTODY = "equipment_in_custody"
    RETURN_DEADLINE_PASSED = "return_deadline_passed"
    STATUS_NOT_RETURNABLE = "status_not_returnable"
    # M04 实物归还确认与违约。
    NO_CUSTODY = "no_custody"
    INVALID_RECEIVED_AT = "invalid_received_at"
    VIOLATION_NOT_FOUND = "violation_not_found"
    # M05 消息通知。
    NOTIFICATION_NOT_FOUND = "notification_not_found"


# 仍然占用设备/计入个人并发额度的预约状态。
ACTIVE_RESERVATION_STATUSES = frozenset({
    ReservationStatus.PENDING.value, ReservationStatus.APPROVED.value, ReservationStatus.IN_USE.value,
})
# 用户可自助取消的状态（管理员另行处置其余状态）。
SELF_CANCELLABLE_STATUSES = frozenset({
    ReservationStatus.PENDING.value, ReservationStatus.APPROVED.value,
})


# (type, code, name, sort_order)：ORM 种子与 MySQL 脚本共同的字典内容。
DICT_SEED: tuple[tuple[str, str, str, int], ...] = (
    (DictType.ROLE.value, "student", "学生", 10),
    (DictType.ROLE.value, "teacher", "教师", 20),
    (DictType.ROLE.value, "admin", "管理员", 30),
    (DictType.VIOLATION_TYPE.value, "no_show", "未签到", 10),
    (DictType.VIOLATION_TYPE.value, "late_return", "逾期未归还", 20),
    (DictType.EQUIPMENT_CATEGORY.value, "computer", "计算机", 10),
    (DictType.EQUIPMENT_CATEGORY.value, "network", "网络设备", 20),
    (DictType.EQUIPMENT_CATEGORY.value, "embedded", "嵌入式开发", 30),
    (DictType.EQUIPMENT_CATEGORY.value, "instrument", "仪器仪表", 40),
    (DictType.EQUIPMENT_CATEGORY.value, "other", "其他", 50),
)

# 暂停接单的实物持有原因：设备在此期间不接受新预约。
SUSPENDING_HOLD_REASONS = frozenset({CustodyHoldReason.OVERDUE.value, CustodyHoldReason.ADMIN_PENDING.value})
