"""按本地日期聚合个人申请和教学实物记录。"""

import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
from io import StringIO

from sqlalchemy import select

from app.core.exceptions import ApiError
from app.core.timeutil import iso_utc, local_date, local_start_of_day, utcnow, zone
from app.models.approval import ApprovalLog, Violation
from app.models.reservation import Reservation
from app.models.resource import Equipment, Lab, LabOpenHour
from app.models.teaching import TeachingLoan, TeachingPlan, TeachingSession
from app.services.resource_service import SLOT_MINUTES, open_local_slot_starts

FIELDS = {
    "applications": "申请总数", "reservations": "有效预约量", "approved": "批准数",
    "violations": "违约数", "approval_rate": "审批通过率", "violation_rate": "违约率",
    "service_minutes": "按当前开放配置估算服务分钟", "actual_minutes": "实际使用分钟",
    "utilization": "估算设备使用率", "teaching_minimum": "教学预留台次",
    "teaching_collected": "教学实际领用台次", "unreturned": "当前未归还台次",
}


def _period(day, grain):
    if grain == "week":
        return (day - timedelta(days=day.weekday())).isoformat()
    if grain == "month":
        return day.strftime("%Y-%m")
    return day.isoformat()


def _days(start, end):
    return (start + timedelta(days=offset) for offset in range((end - start).days + 1))


def _public(values):
    def rate(numerator, denominator):
        return round(numerator / denominator, 4) if denominator else None

    result = {key: values[key] for key in FIELDS}
    result.update(actual_minutes=round(values["actual_minutes"], 2),
                  approval_rate=rate(values["approved"], values["applications"]),
                  violation_rate=rate(values["violations"], values["approved"]),
                  utilization=rate(values["actual_minutes"], values["service_minutes"]))
    return result


def _usage(groups, grain, tz, start, end, held_at, returned_at, now):
    actual_end = returned_at or now
    first = max(start, local_date(held_at, tz))
    last = min(end, local_date(actual_end, tz))
    for day in _days(first, last):
        first_in_day = max(held_at, local_start_of_day(day, tz))
        last_in_day = min(actual_end, local_start_of_day(day + timedelta(days=1), tz))
        minutes = (last_in_day - first_in_day).total_seconds() / 60
        if minutes > 0:
            groups[_period(day, grain)]["actual_minutes"] += minutes


def _csv(rows, metadata, totals):
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["统计开始日期", "统计结束日期", "分组", "实验室ID", "类型", "设备ID", "统计时间UTC"])
    writer.writerow(metadata)
    writer.writerow(["周期起点", *FIELDS.values()])
    for row in [{"period": "合计", **totals}, *rows]:
        writer.writerow([row["period"], *(row[key] for key in FIELDS)])
    return buffer.getvalue()


def report(db, start: date, end: date, grain: str, lab_id, category, equipment_id):
    if start > end or (end - start).days >= 180 or start.year < 2000 or end.year > 2099:
        raise ApiError(400, "统计日期须在 2000 至 2099 年内，区间最长 180 天")
    now = utcnow()
    groups = {_period(day, grain): Counter() for day in _days(start, end)}
    query = select(Equipment, Lab).join(Lab, Lab.id == Equipment.lab_id)
    for column, value in ((Lab.id, lab_id), (Equipment.category_code, category), (Equipment.id, equipment_id)):
        if value is not None:
            query = query.where(column == value)
    equipment = {eq.id: (eq, lab) for eq, lab in db.execute(query)}
    scopes = {(lab.id, eq.category_code): lab for eq, lab in equipment.values()}
    if lab_id is not None:
        labs = {lab_id}
    else:
        labs = {lab.id for _, lab in equipment.values()}
    if labs:
        sessions = db.scalars(select(TeachingSession).join(TeachingPlan).where(
            TeachingPlan.status == "approved", TeachingSession.lab_id.in_(labs),
            TeachingSession.start_at >= local_start_of_day(start - timedelta(days=2), zone("UTC")),
            TeachingSession.start_at < local_start_of_day(end + timedelta(days=3), zone("UTC"))))
        for session in sessions:
            lab = scopes.get((session.lab_id, session.category_code))
            if lab is None or equipment_id is not None:
                continue
            day = local_date(session.start_at, zone(lab.time_zone))
            if start <= day <= end:
                groups[_period(day, grain)]["teaching_minimum"] += session.minimum

    if equipment:
        hours = defaultdict(list)
        for row in db.scalars(select(LabOpenHour).where(LabOpenHour.lab_id.in_(labs))):
            hours[row.lab_id, row.weekday].append(row)
        active_counts = Counter(lab.id for eq, lab in equipment.values()
                                if lab.is_active and eq.status == "active" and not eq.archived_at)
        for lab_id_key, count in active_counts.items():
            lab = next(lab for _, lab in equipment.values() if lab.id == lab_id_key)
            tz = zone(lab.time_zone)
            for day in _days(start, end):
                slots = open_local_slot_starts(day, hours[lab.id, day.isoweekday()], tz)
                groups[_period(day, grain)]["service_minutes"] += sum(
                    min(SLOT_MINUTES, max(0, (now - slot).total_seconds() / 60)) for slot in set(slots)
                ) * count
        lower = local_start_of_day(start - timedelta(days=2), zone("UTC"))
        upper = local_start_of_day(end + timedelta(days=3), zone("UTC"))
        application_days = select(Reservation).where(
            Reservation.equipment_id.in_(equipment), Reservation.created_at >= lower, Reservation.created_at < upper
        ).subquery()
        facts = db.execute(select(application_days.c.id, application_days.c.equipment_id,
                                  application_days.c.created_at, application_days.c.status,
                                  ApprovalLog.decision,
                                  select(Violation.id).where(Violation.reservation_id == application_days.c.id)
                                  .exists().label("violated"))
                           .outerjoin(ApprovalLog, ApprovalLog.reservation_id == application_days.c.id))
        for _, eq_id, created, status, decision, violated in facts:
            local_day = local_date(created, zone(equipment[eq_id][1].time_zone))
            if start <= local_day <= end:
                counts = groups[_period(local_day, grain)]
                counts["applications"] += 1
                counts["reservations"] += status not in {"cancelled", "rejected"}
                counts["approved"] += decision == "approve"
                counts["violations"] += decision == "approve" and violated

        personal_use = db.scalars(select(Reservation).where(
            Reservation.equipment_id.in_(equipment), Reservation.checked_in_at < upper,
            (Reservation.returned_at.is_(None) | (Reservation.returned_at > lower))))
        for row in personal_use:
            tz = zone(equipment[row.equipment_id][1].time_zone)
            _usage(groups, grain, tz, start, end, row.checked_in_at, row.returned_at, now)
            day = local_date(row.checked_in_at, tz)
            if start <= day <= end and row.returned_at is None:
                groups[_period(day, grain)]["unreturned"] += 1

        loans = db.scalars(select(TeachingLoan).where(
            TeachingLoan.equipment_id.in_(equipment), TeachingLoan.collected_at < upper,
            (TeachingLoan.returned_at.is_(None) | (TeachingLoan.returned_at > lower))))
        for loan in loans:
            tz = zone(equipment[loan.equipment_id][1].time_zone)
            day = local_date(loan.collected_at, tz)
            if start <= day <= end:
                group = groups[_period(day, grain)]
                group["teaching_collected"] += 1
                group["unreturned"] += loan.returned_at is None
            _usage(groups, grain, tz, start, end, loan.collected_at, loan.returned_at, now)

    rows = [{"period": key, **_public(counts)} for key, counts in groups.items()]
    overall = Counter()
    for counts in groups.values():
        overall.update(counts)
    totals = _public(overall)
    snapshot = iso_utc(now)
    return {"items": rows, "totals": totals, "snapshot": snapshot,
            "csv": _csv(rows, (start, end, grain, lab_id, category, equipment_id, snapshot), totals),
            "service_basis": "服务时长用当前台账和开放配置估算，已流逝时段计入。逐台筛选不分摊未绑定设备的教学预留量。"}

