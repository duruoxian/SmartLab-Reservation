"""实验室、设备、账号状态和审计记录管理。"""

from datetime import time
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from pydantic import ValidationError
from sqlalchemy import delete, or_, select

from app.core.database import begin_write
from app.core.exceptions import ApiError
from app.core.timeutil import iso_utc, utcnow, zone
from app.models.admin_schemas import EquipmentForm
from app.models.entities import OperationLog, User
from app.models.enums import AccountStatus, SELF_CANCELLABLE_STATUSES
from app.models.reservation import EquipmentCustody, Reservation
from app.models.resource import Equipment, Lab, LabOpenHour
from app.models.teaching import TeachingPlan, TeachingSession
from app.repos import resource_repo, teaching_repo, user_repo
from app.services.reservation_service import cancel_without_penalty
from app.services.user_service import public_user


def _get(db, model, key):
    row = db.get(model, key, with_for_update=True)
    if row is None:
        raise ApiError(404, "管理记录不存在")
    return row


def _audit(db, actor, action, target, key, detail=None):
    user_repo.record_operation(db, action, "success", int(utcnow().timestamp()), actor_id=actor.id,
                               target_type=target, target_id=str(key), detail=detail)


def _has_course(db, lab_id, category=None):
    query = (select(TeachingSession.id).join(TeachingPlan)
             .where(TeachingPlan.status == "approved", TeachingSession.lab_id == lab_id,
                    TeachingSession.end_at > utcnow()))
    if category is not None:
        query = query.where(TeachingSession.category_code == category)
    return db.scalar(query.limit(1)) is not None


def labs(db):
    return [{"id": row.id, "lab_code": row.lab_code, "lab_name": row.lab_name, "location": row.location,
             "time_zone": row.time_zone, "is_active": row.is_active,
             "open_hours": [{"weekday": hour.weekday, "opens_at": hour.opens_at.strftime("%H:%M"),
                             "closes_at": hour.closes_at.strftime("%H:%M")}
                            for hour in resource_repo.list_open_hours(db, row.id)]}
            for row in db.scalars(select(Lab).order_by(Lab.id))]


def equipment(db, keyword="", page=1):
    query = select(Equipment)
    if keyword:
        query = query.where(or_(Equipment.equipment_code.contains(keyword, autoescape=True),
                                Equipment.equipment_name.contains(keyword, autoescape=True)))
    return [{**{key: getattr(row, key) for key in EquipmentForm.model_fields},
             "id": row.id, "archived_at": iso_utc(row.archived_at) if row.archived_at else None}
            for row in db.scalars(query.order_by(Equipment.id).offset((page - 1) * 50).limit(50))]


def save_lab(db, actor, form, key=None):
    begin_write(db)
    existing = _get(db, Lab, key) if key is not None else None
    try:
        zone(form.time_zone)
    except ValueError as error:
        raise ApiError(400, "请提供有效的 IANA 时区") from error
    if db.scalar(select(Lab.id).where(Lab.lab_code == form.lab_code, Lab.id != (key or 0))):
        raise ApiError(409, "实验室编号已存在")
    if existing and not form.is_active and db.scalar(select(Equipment.id).where(
            Equipment.lab_id == key, Equipment.archived_at.is_(None),
            Equipment.status != "disabled").limit(1)):
        raise ApiError(409, "实验室还有在册启用或维护设备，请先处置设备")
    if existing and (not form.is_active or form.open_hours is not None
                     or existing.time_zone != form.time_zone):
        personal = db.scalar(select(Reservation.id).join(Equipment).where(
            Equipment.lab_id == key, Reservation.status.in_(SELF_CANCELLABLE_STATUSES),
            Reservation.end_at > utcnow()).limit(1))
        if _has_course(db, key) or personal:
            raise ApiError(409, "实验室还有有效预约或已批准课次，请先协调")
    hours = form.open_hours
    if hours is not None:
        for index, row in enumerate(sorted(hours, key=lambda item: (item.weekday, item.opens_at))):
            if (row.opens_at >= row.closes_at or any(
                    clock.tzinfo is not None or clock.minute % 30 or clock.second or clock.microsecond
                    for clock in (row.opens_at, row.closes_at))):
                raise ApiError(400, "开放时段须按半小时对齐，且结束晚于开始")
            if any(other.weekday == row.weekday and other.opens_at < row.closes_at
                   and other.closes_at > row.opens_at for other in hours if other is not row):
                raise ApiError(400, "同一天的开放时段不得重叠", {"row": index + 1})
    values = form.model_dump(exclude={"open_hours"})
    lab = existing or Lab(**values)
    if existing:
        for field, value in values.items():
            setattr(lab, field, value)
    else:
        db.add(lab)
        db.flush()
    if hours is not None:
        db.execute(delete(LabOpenHour).where(LabOpenHour.lab_id == lab.id))
        db.add_all(LabOpenHour(lab_id=lab.id, **hour.model_dump()) for hour in hours)
    elif not existing:
        db.add_all(LabOpenHour(lab_id=lab.id, weekday=day, opens_at=time(8), closes_at=time(18))
                   for day in range(1, 6))
    _audit(db, actor, "admin_lab_save", "lab", lab.id)
    db.commit()
    return {"id": lab.id}


def _add_or_update(db, form, row=None):
    lab = _get(db, Lab, form.lab_id)
    if not lab.is_active and form.status != "disabled":
        raise ApiError(409, "不能在停用实验室启用设备")
    if form.category_code not in {item.code for item in resource_repo.category_items(db)}:
        raise ApiError(400, "设备类型不存在")
    duplicate = db.scalar(select(Equipment.id).where(
        Equipment.equipment_code == form.equipment_code, Equipment.id != (row.id if row else 0)))
    if duplicate:
        raise ApiError(409, "设备编号已存在")
    if row is None:
        row = Equipment(**form.model_dump())
        db.add(row)
    else:
        if row.archived_at is not None:
            raise ApiError(409, "已归档设备不可修改")
        scope_changed = (row.lab_id, row.category_code) != (form.lab_id, form.category_code)
        if scope_changed or (form.status != row.status and form.status != "active"):
            _check_removal(db, row, allow_course=form.status == "maintenance" and not scope_changed)
        if form.status == "active" and row.status == "maintenance":
            from app.models.teaching import TeachingLoan
            if db.scalar(select(TeachingLoan.id).where(
                    TeachingLoan.equipment_id == row.id, TeachingLoan.needs_review.is_(True)).limit(1)):
                raise ApiError(409, "请先在教学资源页面核查设备异常")
        for field, value in form.model_dump().items():
            setattr(row, field, value)
    db.flush()
    return row


def _check_removal(db, row, *, allow_course=False):
    if db.get(EquipmentCustody, row.id) or teaching_repo.open_loans(db, [row.id]):
        raise ApiError(409, "设备尚未归还")
    if db.scalar(select(Reservation.id).where(
            Reservation.equipment_id == row.id, Reservation.status.in_(SELF_CANCELLABLE_STATUSES),
            Reservation.end_at > utcnow()).limit(1)):
        raise ApiError(409, "设备存在有效预约，请先处置预约")
    if not allow_course and _has_course(db, row.lab_id, row.category_code):
        raise ApiError(409, "设备类型存在已批准课次，请先协调")


def save_equipment(db, actor, form, key=None):
    begin_write(db)
    _get(db, Lab, form.lab_id)
    row = _add_or_update(db, form, _get(db, Equipment, key) if key is not None else None)
    _audit(db, actor, "admin_equipment_save", "equipment", row.id)
    db.commit()
    return {"id": row.id}


def archive_equipment(db, actor, key):
    begin_write(db)
    row = _get(db, Equipment, key)
    if row.archived_at is not None:
        return {"id": key}
    _check_removal(db, row)
    row.archived_at = utcnow()
    row.status = "disabled"
    _audit(db, actor, "admin_equipment_archive", "equipment", key)
    db.commit()
    return {"id": key}


def import_equipment(db, actor, content):
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as error:
        raise ApiError(503, "Excel 导入组件未安装，请安装项目依赖") from error
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 20_000_000:
                raise ApiError(400, "Excel 解压后超出允许大小")
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, ValueError, OSError, KeyError, SyntaxError) as error:
        raise ApiError(400, "请上传有效的 .xlsx 文件") from error
    fields = ("equipment_code", "equipment_name", "lab_id", "category_code", "model")
    begin_write(db)
    errors, count = [], 0
    try:
        rows = workbook.active.iter_rows(max_col=len(fields), values_only=True)
        if next(rows, ()) != fields:
            raise ApiError(400, "Excel 首行须依次为 " + "、".join(fields))
        for line, values in enumerate(rows, 2):
            if line > 1001:
                raise ApiError(400, "每次最多导入 1000 行")
            if all(value is None for value in values):
                continue
            try:
                if any(isinstance(value, str) and value.startswith("=") for value in values):
                    raise ApiError(400, "请使用文本或数字，不能填写公式")
                form = EquipmentForm.model_validate(dict(zip(fields, values)))
                _add_or_update(db, form)
                count += 1
            except ValidationError as error:
                errors.append({"row": line, "message": "请检查字段 " + "、".join(
                    str(item["loc"][0]) for item in error.errors())})
            except ApiError as error:
                errors.append({"row": line, "message": error.message})
    finally:
        workbook.close()
    if errors:
        raise ApiError(400, "导入校验失败", {"errors": errors})
    if not count:
        raise ApiError(400, "没有可导入的设备数据")
    _audit(db, actor, "admin_equipment_import", "equipment", "batch", str(count))
    db.commit()
    return {"imported": count}


def users(db, keyword, role, page):
    query = select(User)
    if keyword:
        query = query.where(or_(User.user_no.contains(keyword, autoescape=True),
                                User.name.contains(keyword, autoescape=True)))
    if role:
        query = query.where(User.role == role)
    return [public_user(row) for row in db.scalars(query.order_by(User.id).offset((page - 1) * 50).limit(50))]


def set_user_status(db, actor, user_id, enabled):
    begin_write(db)
    if actor.id == user_id:
        raise ApiError(403, "不能停用或启用自己的账号")
    user = _get(db, User, user_id)
    user.status = AccountStatus.ENABLED.value if enabled else AccountStatus.DISABLED.value
    cancelled = 0
    if not enabled:
        now = utcnow()
        user_repo.remove_sessions(db, user_id)
        rows = db.execute(select(Reservation, Equipment, Lab).join(Equipment, Equipment.id == Reservation.equipment_id)
                          .join(Lab, Lab.id == Equipment.lab_id).where(
            Reservation.user_id == user_id, Reservation.status.in_(SELF_CANCELLABLE_STATUSES),
            Reservation.checked_in_at.is_(None)).order_by(Equipment.id, Reservation.id).with_for_update())
        for booking, eq, lab in rows:
            cancel_without_penalty(db, booking, eq, lab, actor.id, "账号已禁用，免责取消", now)
            cancelled += 1
    _audit(db, actor, "admin_user_status", "user", user.id, user.status)
    db.commit()
    return {"user": public_user(user), "cancelled": cancelled}


def operations(db, actor_id, action, since, until, page):
    query = select(OperationLog)
    for column, value in ((OperationLog.actor_id, actor_id), (OperationLog.action, action)):
        if value is not None:
            query = query.where(column == value)
    if since is not None:
        query = query.where(OperationLog.created_at >= since)
    if until is not None:
        query = query.where(OperationLog.created_at < until)
    return [{key: getattr(row, key) for key in (
        "id", "actor_id", "target_user_id", "action", "result", "created_at", "target_type", "target_id", "detail")}
            for row in db.scalars(query.order_by(OperationLog.id.desc()).offset((page - 1) * 50).limit(50))]

