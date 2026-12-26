"""教学计划、容量复核、调课和统一领还。"""

from collections import Counter
from datetime import timedelta

from sqlalchemy import select

from app.core.database import begin_write
from app.core.exceptions import ApiError
from app.core.timeutil import as_utc, iso_utc, to_local, utcnow, zone
from app.models.entities import User
from app.models.enums import AccountStatus, SELF_CANCELLABLE_STATUSES
from app.models.notification import NotificationEvent
from app.models.reservation import EquipmentCustody, Reservation
from app.models.resource import Equipment, Lab
from app.models.teaching import TeachingAssignment, TeachingChange, TeachingLoan, TeachingPlan, TeachingSession, TeachingTerm
from app.repos import reservation_repo, resource_repo, teaching_repo, user_repo


def _get(db, model, key, *, lock=False):
    row = db.get(model, key, with_for_update=lock)
    if row is None:
        raise ApiError(404, "教学记录或资源不存在")
    return row


def _audit(db, actor, action, entity, key, detail=""):
    user_repo.record_operation(db, action, "success", int(utcnow().timestamp()), actor_id=actor.id,
                               target_type=entity, target_id=str(key), detail=detail)


def _notice(db, key, recipient, title, content):
    db.add(NotificationEvent(event_key=key, event_type="teaching_feedback",
                             payload={"user_id": recipient, "title": title, "content": content}))


def create_term(db, actor, form):
    begin_write(db)
    if form.starts_on > form.ends_on or (form.ends_on - form.starts_on).days > 366:
        raise ApiError(400, "学期起止日期无效，跨度须不超过 366 天")
    if db.scalar(select(TeachingTerm.id).where(TeachingTerm.name == form.name)):
        raise ApiError(409, "学期名称已存在")
    row = TeachingTerm(**form.model_dump())
    db.add(row)
    db.flush()
    _audit(db, actor, "teaching_term_create", "teaching_term", row.id)
    db.commit()
    return {"id": row.id}


def assign(db, actor, form):
    begin_write(db)
    _get(db, TeachingTerm, form.term_id, lock=True)
    teacher = _get(db, User, form.teacher_id)
    if teacher.role != "teacher" or teacher.status != AccountStatus.ENABLED.value:
        raise ApiError(400, "请选择启用的教师账号")
    existing = db.scalar(select(TeachingAssignment).where(
        TeachingAssignment.term_id == form.term_id, TeachingAssignment.course == form.course,
        TeachingAssignment.teacher_id == form.teacher_id))
    if existing is not None:
        return {"id": existing.id}
    row = TeachingAssignment(**form.model_dump())
    db.add(row)
    db.flush()
    _audit(db, actor, "teaching_assignment_verify", "teaching_assignment", row.id)
    db.commit()
    return {"id": row.id}


def assignments(db, actor):
    query = (select(TeachingAssignment, TeachingTerm, User).join(TeachingTerm, TeachingTerm.id == TeachingAssignment.term_id)
             .join(User, User.id == TeachingAssignment.teacher_id).order_by(TeachingTerm.starts_on.desc(),
                                                                           TeachingAssignment.course))
    if actor.role == "teacher":
        query = query.where(TeachingAssignment.teacher_id == actor.id)
    return [{"id": a.id, "term_id": t.id, "term": t.name, "course": a.course, "teacher_id": u.id,
             "teacher": u.name, "starts_on": t.starts_on.isoformat(), "ends_on": t.ends_on.isoformat()}
            for a, t, u in db.execute(query)]


def _validate_session(db, term, lab, start, end, category):
    tz = zone(lab.time_zone)
    local_start, local_end = to_local(start, tz), to_local(end, tz)
    if not lab.is_active:
        raise ApiError(409, "实验室已停用")
    if category not in {item.code for item in resource_repo.category_items(db)}:
        raise ApiError(400, "设备类型不存在")
    if (start <= utcnow() or end <= start or local_start.date() != local_end.date()
            or not term.starts_on <= local_start.date() <= term.ends_on):
        raise ApiError(400, "课次须在学期内的同一天，且开始时间须在未来")
    hours = resource_repo.list_open_hours(db, lab.id)
    if not any(row.weekday == local_start.isoweekday() and row.opens_at <= local_start.time()
               and row.closes_at >= local_end.time() for row in hours):
        raise ApiError(400, "课次须在实验室开放时段内")


def submit(db, actor, form, plan_id=None):
    begin_write(db)
    assignment = _get(db, TeachingAssignment, form.assignment_id, lock=True)
    if assignment.teacher_id != actor.id:
        raise ApiError(403, "只能申报本人任课")
    term = _get(db, TeachingTerm, assignment.term_id)
    plans = list(db.scalars(select(TeachingPlan).where(TeachingPlan.assignment_id == assignment.id)))
    if any(plan.id != plan_id and plan.status in {"pending", "approved", "deferred"} for plan in plans):
        raise ApiError(409, "已存在有效计划，请在原计划上协调或调课")
    ordered = sorted(form.sessions, key=lambda session: session.start_at)
    for index, session in enumerate(ordered):
        lab = _get(db, Lab, session.lab_id)
        _validate_session(db, term, lab, session.start_at, session.end_at, session.category_code)
        if index and ordered[index - 1].end_at > session.start_at:
            raise ApiError(409, "同一任课计划的课次不能重叠")
    if plan_id is None:
        plan = TeachingPlan(assignment_id=assignment.id, status="pending")
        db.add(plan)
        db.flush()
    else:
        plan = _get(db, TeachingPlan, plan_id, lock=True)
        if plan.assignment_id != assignment.id or plan.status not in {"deferred", "rejected"}:
            raise ApiError(409, "只有本人暂缓或驳回的计划可以重新申报")
        for old in db.scalars(select(TeachingSession).where(TeachingSession.plan_id == plan.id)):
            db.delete(old)
        plan.status, plan.opinion = "pending", ""
    db.add_all(TeachingSession(plan_id=plan.id, **session.model_dump()) for session in ordered)
    _audit(db, actor, "teaching_plan_submit", "teaching_plan", plan.id)
    db.commit()
    return {"id": plan.id, "status": plan.status}


def _change_view(change):
    return {"id": change.id, "start_at": iso_utc(change.start_at), "end_at": iso_utc(change.end_at),
            "reason": change.reason, "status": change.status, "opinion": change.opinion}


def plans(db, actor):
    query = (select(TeachingPlan, TeachingAssignment, User).join(TeachingAssignment, TeachingAssignment.id == TeachingPlan.assignment_id)
             .join(User, User.id == TeachingAssignment.teacher_id).order_by(TeachingPlan.id.desc()))
    if actor.role == "teacher":
        query = query.where(TeachingAssignment.teacher_id == actor.id)
    output = []
    for plan, assignment, teacher in db.execute(query):
        sessions = []
        for session in db.scalars(select(TeachingSession).where(
                TeachingSession.plan_id == plan.id).order_by(TeachingSession.start_at)):
            changes = db.scalars(select(TeachingChange).where(TeachingChange.session_id == session.id)
                                 .order_by(TeachingChange.id.desc()))
            loans = db.execute(select(TeachingLoan, Equipment).join(Equipment, Equipment.id == TeachingLoan.equipment_id).where(
                TeachingLoan.session_id == session.id).order_by(TeachingLoan.id))
            sessions.append({"id": session.id, "lab_id": session.lab_id, "category_code": session.category_code,
                             "start_at": iso_utc(session.start_at), "end_at": iso_utc(session.end_at),
                             "minimum": session.minimum, "changes": [_change_view(change) for change in changes],
                             "loans": [{"id": loan.id, "equipment_id": eq.id, "code": eq.equipment_code,
                                        "collected_at": iso_utc(loan.collected_at),
                                        "returned_at": iso_utc(loan.returned_at) if loan.returned_at else None,
                                        "condition": loan.condition, "needs_review": loan.needs_review}
                                       for loan, eq in loans]})
        output.append({"id": plan.id, "assignment_id": assignment.id, "course": assignment.course,
                       "teacher": teacher.name, "status": plan.status, "opinion": plan.opinion,
                       "sessions": sessions})
    return output


def _scope_equipment(db, session, *, lock):
    query = select(Equipment).where(
        Equipment.lab_id == session.lab_id, Equipment.category_code == session.category_code,
        Equipment.archived_at.is_(None)).order_by(Equipment.id)
    return list(db.scalars(query.with_for_update() if lock else query))


def _capacity(db, session, start, end, *, moving=False, lock=False):
    equipment = _scope_equipment(db, session, lock=lock)
    active = {eq.id for eq in equipment if eq.status == "active"}
    approved = [row for row in teaching_repo.overlapping_sessions(db, session.lab_id, session.category_code,
                                                                start, end) if row.id != session.id]
    personal_query = select(Reservation).where(
        Reservation.equipment_id.in_([eq.id for eq in equipment]), Reservation.status.in_(SELF_CANCELLABLE_STATUSES),
        Reservation.checked_in_at.is_(None), Reservation.start_at < end, Reservation.end_at > start
    ).order_by(Reservation.id)
    conflicts = list(db.scalars(personal_query.with_for_update() if lock else personal_query))
    custodians = db.execute(select(EquipmentCustody, Reservation).join(
        Reservation, Reservation.id == EquipmentCustody.reservation_id
    ).where(EquipmentCustody.equipment_id.in_(active))).all()
    classroom_loans = teaching_repo.open_loans(db, active)
    sessions_by_id = {loan.session_id: db.get(TeachingSession, loan.session_id)
                      for loan in classroom_loans.values()}
    now = utcnow()
    boundaries = {start} | {max(start, row.start_at) for row in approved}
    if not moving:
        boundaries |= {max(start, row.start_at) for row in conflicts}
    capacities = []
    for point in boundaries:
        overlapping = {row.id: row.minimum for row in approved if row.start_at <= point < row.end_at}
        unavailable = {hold.equipment_id for hold, booking in custodians
                       if booking.end_at <= now or point < booking.end_at}
        held_by_class = Counter()
        for eq_id, loan in classroom_loans.items():
            holder = sessions_by_id[loan.session_id]
            if loan.session_id in overlapping:
                held_by_class[loan.session_id] += 1
            elif holder.end_at <= now or point < holder.end_at:
                unavailable.add(eq_id)
        if not moving:
            unavailable.update(row.equipment_id for row in conflicts if row.start_at <= point < row.end_at)
        allocated = sum(max(required, held_by_class[key]) for key, required in overlapping.items())
        capacities.append(max(0, len(active - unavailable) - allocated))
    safeguarded = sum(booking.end_at <= now or booking.end_at > start for _, booking in custodians)
    available = min(capacities)
    return {"session_id": session.id, "available": available, "minimum": session.minimum,
            "shortage": max(0, session.minimum - available), "conflicts": len(conflicts),
            "protected": safeguarded}, conflicts


def _review_reason(form):
    if form.decision == "reject" and not form.opinion:
        raise ApiError(400, "驳回时须填写原因")


def review_plan(db, actor, plan_id, form):
    _review_reason(form)
    begin_write(db)
    plan = _get(db, TeachingPlan, plan_id, lock=True)
    assignment = _get(db, TeachingAssignment, plan.assignment_id)
    if assignment.teacher_id == actor.id:
        raise ApiError(403, "不能审核本人计划")
    if plan.status not in {"pending", "deferred"}:
        raise ApiError(409, "计划当前状态不可审核")
    term = _get(db, TeachingTerm, assignment.term_id)
    sessions = list(db.scalars(select(TeachingSession).where(TeachingSession.plan_id == plan.id)
                              .order_by(TeachingSession.lab_id, TeachingSession.id)))
    checks = []
    for session in sessions if form.decision == "approve" else ():
        lab = _get(db, Lab, session.lab_id, lock=True)
        _validate_session(db, term, lab, session.start_at, session.end_at, session.category_code)
        result, _ = _capacity(db, session, session.start_at, session.end_at, lock=True)
        checks.append(result)
    if form.decision == "reject":
        plan.status, plan.opinion = "rejected", form.opinion
    elif any(row["shortage"] or row["conflicts"] for row in checks):
        plan.status = "deferred"
        plan.opinion = form.opinion or "存在容量缺口或已有个人预约，请协调后重新审核。"
    else:
        plan.status, plan.opinion = "approved", form.opinion
    now = utcnow()
    labels = {"approved": "通过", "rejected": "驳回", "deferred": "暂缓"}
    _notice(db, f"teaching_plan:{plan.id}:{now.timestamp()}", assignment.teacher_id, "教学计划审核结果",
            f"《{assignment.course}》计划{labels[plan.status]}。{plan.opinion}")
    _audit(db, actor, "teaching_plan_review", "teaching_plan", plan.id, plan.status)
    db.commit()
    return {"status": plan.status, "opinion": plan.opinion, "checks": checks}


def _session_owner(db, actor, session_id, *, lock=False):
    session = _get(db, TeachingSession, session_id, lock=lock)
    plan = _get(db, TeachingPlan, session.plan_id)
    assignment = _get(db, TeachingAssignment, plan.assignment_id)
    if actor.role != "admin" and assignment.teacher_id != actor.id:
        raise ApiError(403, "只能办理本人任课")
    if plan.status != "approved":
        raise ApiError(409, "计划尚未批准")
    return session, assignment


def _can_move(db, session):
    if session.start_at <= utcnow() or db.scalar(select(TeachingLoan.id).where(
            TeachingLoan.session_id == session.id).limit(1)):
        raise ApiError(409, "已上课或发生领用的课次不能调课")


def _validate_change(db, session, assignment, target, *, preview=False, reviewing=False):
    # 不同课次可同时申请同一时段，写事务按计划串行复核，不能只锁各自的课次。
    if not preview:
        _get(db, TeachingPlan, session.plan_id, lock=True)
    _can_move(db, session)
    lab = _get(db, Lab, session.lab_id, lock=reviewing)
    term = _get(db, TeachingTerm, assignment.term_id)
    _validate_session(db, term, lab, target.start_at, target.end_at, session.category_code)
    if teaching_repo.has_plan_overlap(db, session, target.start_at, target.end_at):
        raise ApiError(409, "同一任课计划的课次不能重叠")
    return lab


def propose_change(db, actor, session_id, form, *, preview=False):
    if not preview:
        begin_write(db)
    session, assignment = _session_owner(db, actor, session_id, lock=not preview)
    _validate_change(db, session, assignment, form, preview=preview)
    info, _ = _capacity(db, session, form.start_at, form.end_at, moving=True)
    if preview:
        return info
    if db.scalar(select(TeachingChange.id).where(
            TeachingChange.session_id == session.id, TeachingChange.status.in_(("pending", "deferred")))):
        raise ApiError(409, "该课次已有待处理调课")
    change = TeachingChange(session_id=session.id, **form.model_dump())
    db.add(change)
    db.flush()
    _audit(db, actor, "teaching_change_submit", "teaching_change", change.id)
    db.commit()
    return {**_change_view(change), "check": info}


def review_change(db, actor, change_id, form):
    _review_reason(form)
    begin_write(db)
    change = _get(db, TeachingChange, change_id, lock=True)
    session, assignment = _session_owner(db, actor, change.session_id, lock=True)
    if assignment.teacher_id == actor.id:
        raise ApiError(403, "不能审核本人调课")
    if change.status not in {"pending", "deferred"}:
        raise ApiError(409, "调课当前状态不可审核")
    check, cancelled = None, 0
    now = utcnow()
    if form.decision == "reject":
        change.status, change.opinion = "rejected", form.opinion
    else:
        lab = _validate_change(db, session, assignment, change, reviewing=True)
        check, conflicts = _capacity(db, session, change.start_at, change.end_at, moving=True, lock=True)
        if check["shortage"]:
            change.status = "deferred"
            change.opinion = form.opinion or f"缺少 {check['shortage']} 台，请协调后重新审核。"
        else:
            from app.services.reservation_service import cancel_without_penalty
            for booking in conflicts:
                eq = db.get(Equipment, booking.equipment_id)
                cancel_without_penalty(db, booking, eq, lab, actor.id, "教学调课，免责取消", now)
            cancelled = len(conflicts)
            session.start_at, session.end_at = change.start_at, change.end_at
            change.status, change.opinion = "approved", form.opinion
    labels = {"approved": "通过", "rejected": "驳回", "deferred": "暂缓"}
    _notice(db, f"teaching_change:{change.id}:{now.timestamp()}", assignment.teacher_id, "教学调课审核结果",
            f"《{assignment.course}》调课{labels[change.status]}。{change.opinion}")
    _audit(db, actor, "teaching_change_review", "teaching_change", change.id, change.status)
    db.commit()
    return {**_change_view(change), "check": check, "cancelled": cancelled}


def collect(db, actor, session_id, form):
    begin_write(db)
    session, _ = _session_owner(db, actor, session_id, lock=True)
    now = utcnow()
    if not session.start_at <= now < session.end_at:
        raise ApiError(409, "请在课堂时段内办理统一领用")
    lab = _get(db, Lab, session.lab_id, lock=True)
    equipment = {eq.id: eq for eq in _scope_equipment(db, session, lock=True)}
    active = {key for key, eq in equipment.items() if eq.status == "active"}
    if not lab.is_active or not form.equipment_ids <= active:
        raise ApiError(409, "所选设备包含停用、维修或不同实验室、类型的设备")
    held = teaching_repo.open_loans(db, active)
    personal = set(db.scalars(select(EquipmentCustody.equipment_id).where(
        EquipmentCustody.equipment_id.in_(active))))
    used = set(db.scalars(select(TeachingLoan.equipment_id).where(TeachingLoan.session_id == session.id)))
    allocatable = active - held.keys() - personal - used
    if not form.equipment_ids <= allocatable:
        raise ApiError(409, "设备尚未交回或已在该课次登记")
    others = teaching_repo.overlapping_sessions(db, session.lab_id, session.category_code, now, session.end_at)
    held_counts = Counter(loan.session_id for loan in held.values())
    rest = [row for row in others if row.id != session.id]
    points = {now} | {max(now, row.start_at) for row in rest}
    spare_needed = max(sum(max(0, row.minimum - held_counts[row.id]) for row in rest
                           if row.start_at <= point < row.end_at) for point in points)
    if len(active - held.keys() - personal - form.equipment_ids) < spare_needed:
        raise ApiError(409, "本次领用会占用重叠课次的最低保障量")
    db.add_all(TeachingLoan(session_id=session.id, equipment_id=key, collected_at=now)
               for key in sorted(form.equipment_ids))
    _audit(db, actor, "teaching_collect", "teaching_session", session.id, str(len(form.equipment_ids)))
    db.commit()
    return {"collected": len(form.equipment_ids)}


def return_equipment(db, actor, session_id, form):
    begin_write(db)
    session, _ = _session_owner(db, actor, session_id, lock=True)
    _get(db, Lab, session.lab_id, lock=True)
    equipment = {eq.id: eq for eq in _scope_equipment(db, session, lock=True)}
    held = teaching_repo.open_loans(db, form.equipment_ids)
    if any(key not in held or held[key].session_id != session.id for key in form.equipment_ids):
        raise ApiError(409, "所选设备不属于本课次的待归还记录")
    for key, loan in held.items():
        loan.returned_at, loan.condition, loan.needs_review = utcnow(), form.condition, form.needs_review
        if form.needs_review:
            equipment[key].status = "maintenance"
    _audit(db, actor, "teaching_return", "teaching_session", session.id, str(len(held)))
    db.commit()
    return {"returned": len(held)}


def resolve_condition(db, actor, session_id, loan_id):
    begin_write(db)
    session, _ = _session_owner(db, actor, session_id, lock=True)
    loan = _get(db, TeachingLoan, loan_id, lock=True)
    if loan.session_id != session.id or not loan.needs_review:
        raise ApiError(409, "该交接记录无待核查异常")
    loan.needs_review = False
    _audit(db, actor, "teaching_return_verify", "teaching_loan", loan.id)
    db.commit()
    return {"id": loan.id}

