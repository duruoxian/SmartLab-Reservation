"""M02 数据访问：实验室、设备、开放时段、槽位占用与实物交接。"""

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import DictionaryItem
from app.models.enums import DictType, EquipmentStatus
from app.models.reservation import EquipmentCustody, ResSlot
from app.models.resource import Equipment, Lab, LabOpenHour


def category_items(db: Session) -> list[DictionaryItem]:
    return list(db.scalars(
        select(DictionaryItem)
        .where(DictionaryItem.type == DictType.EQUIPMENT_CATEGORY.value)
        .order_by(DictionaryItem.sort_order, DictionaryItem.id)
    ))


def _visible_equipment_filters(admin: bool, include_archived: bool) -> list:
    """非管理员仅见启用实验室中未归档、未停用的设备；管理员默认也排除归档设备。"""
    filters = []
    if not admin:
        filters += [Lab.is_active.is_(True), Equipment.archived_at.is_(None),
                    Equipment.status != EquipmentStatus.DISABLED.value]
    elif not include_archived:
        filters.append(Equipment.archived_at.is_(None))
    return filters


def list_labs(db: Session, *, admin: bool) -> list[tuple[Lab, int]]:
    """按 id 排序的实验室及其可见设备数量（不含归档；非管理员也不含停用）。"""
    equipment_filters = [Equipment.archived_at.is_(None)]
    if not admin:
        equipment_filters.append(Equipment.status != EquipmentStatus.DISABLED.value)
    counts = dict(db.execute(
        select(Equipment.lab_id, func.count(Equipment.id))
        .where(*equipment_filters).group_by(Equipment.lab_id)
    ).all())
    lab_query = select(Lab).order_by(Lab.id)
    if not admin:
        lab_query = lab_query.where(Lab.is_active.is_(True))
    return [(lab, counts.get(lab.id, 0)) for lab in db.scalars(lab_query)]


def list_equipment(
    db: Session, *, admin: bool, lab_id: int | None, category: str | None, keyword: str | None,
    status: str | None, include_archived: bool, page: int, page_size: int,
) -> tuple[list[tuple[Equipment, Lab]], int]:
    filters = _visible_equipment_filters(admin, include_archived)
    if lab_id is not None:
        filters.append(Equipment.lab_id == lab_id)
    if category:
        filters.append(Equipment.category_code == category)
    if status:
        filters.append(Equipment.status == status)
    if keyword:
        # contains(autoescape) 会转义 % 与 _，按字面子串匹配。
        filters.append(or_(
            Equipment.equipment_name.contains(keyword, autoescape=True),
            Equipment.equipment_code.contains(keyword, autoescape=True),
            Equipment.model.contains(keyword, autoescape=True),
        ))
    total = db.scalar(
        select(func.count()).select_from(Equipment).join(Lab, Lab.id == Equipment.lab_id).where(*filters)
    ) or 0
    rows = db.execute(
        select(Equipment, Lab).join(Lab, Lab.id == Equipment.lab_id).where(*filters)
        .order_by(Equipment.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [(equipment, lab) for equipment, lab in rows], total


def get_equipment(db: Session, equipment_id: int, *, admin: bool) -> tuple[Equipment, Lab] | None:
    """详情可见性：非管理员不可见停用/归档/停用实验室设备；管理员可查看归档设备。"""
    filters = _visible_equipment_filters(admin, include_archived=admin)
    row = db.execute(
        select(Equipment, Lab).join(Lab, Lab.id == Equipment.lab_id)
        .where(Equipment.id == equipment_id, *filters)
    ).first()
    return (row[0], row[1]) if row else None


def list_open_hours(db: Session, lab_id: int) -> list[LabOpenHour]:
    return list(db.scalars(
        select(LabOpenHour).where(LabOpenHour.lab_id == lab_id)
        .order_by(LabOpenHour.weekday, LabOpenHour.opens_at)
    ))


def custodies(db: Session, equipment_ids: list[int]) -> dict[int, EquipmentCustody]:
    if not equipment_ids:
        return {}
    rows = db.scalars(select(EquipmentCustody).where(EquipmentCustody.equipment_id.in_(equipment_ids)))
    return {custody.equipment_id: custody for custody in rows}


def reserved_equipment_ids(db: Session, equipment_ids: list[int], slot_start: datetime) -> set[int]:
    """当前 30 分钟槽在 t_res_slot 中有记录的设备集合（一次批量查询，避免 N+1）。"""
    if not equipment_ids:
        return set()
    return set(db.scalars(select(ResSlot.equipment_id).where(
        ResSlot.equipment_id.in_(equipment_ids), ResSlot.slot_start == slot_start,
    )))


def occupied_slot_starts(db: Session, equipment_id: int, start: datetime, end: datetime) -> set[datetime]:
    return set(db.scalars(select(ResSlot.slot_start).where(
        ResSlot.equipment_id == equipment_id, ResSlot.slot_start >= start, ResSlot.slot_start < end,
    )))
