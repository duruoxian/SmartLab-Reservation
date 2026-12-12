"""测试数据工厂：直接经 Service/ORM 创建账号、实验室、设备、预约槽与实物交接记录。"""

from dataclasses import dataclass
from datetime import datetime, time
from uuid import uuid4

from app.core.database import SessionLocal
from app.core.timeutil import utcnow
from app.models.enums import CustodyHoldReason, EquipmentStatus
from app.models.reservation import EquipmentCustody, Reservation, ResSlot
from app.models.resource import Equipment, Lab, LabOpenHour
from app.models.schemas import NewAccount
from app.services.user_service import create_account

DEFAULT_PASSWORD = "TestOnly123"


@dataclass(frozen=True)
class Account:
    id: int
    user_no: str
    password: str
    role: str

    @property
    def login_form(self) -> dict:
        return {"user_no": self.user_no, "password": self.password}


def make_user(role: str = "student", **fields) -> Account:
    values = {"user_no": "u" + uuid4().hex[:9], "name": "测试用户", "college": "计算机学院",
              "major": "软件工程", "phone": "13800138001", "password": DEFAULT_PASSWORD}
    values.update(fields)
    with SessionLocal() as db:
        result = create_account(db, NewAccount(**values), role)
    return Account(id=result["user"]["id"], user_no=values["user_no"], password=values["password"], role=role)


def auth_headers(client, account: Account) -> dict:
    reply = client.post("/api/auth/login", json=account.login_form)
    assert reply.status_code == 200, reply.text
    return {"Authorization": "Bearer " + reply.json()["data"]["token"]}


def make_lab(**fields) -> int:
    values = {"lab_code": "L" + uuid4().hex[:7].upper(), "lab_name": "软件工程实验室", "location": "工科楼 A101",
              "time_zone": "Asia/Shanghai", "is_active": True}
    values.update(fields)
    with SessionLocal.begin() as db:
        lab = Lab(**values)
        db.add(lab)
        db.flush()
        return lab.id


def make_open_hour(lab_id: int, weekday: int = 1, opens_at: str = "08:00", closes_at: str = "22:00") -> int:
    with SessionLocal.begin() as db:
        hour = LabOpenHour(lab_id=lab_id, weekday=weekday, opens_at=time.fromisoformat(opens_at),
                           closes_at=time.fromisoformat(closes_at))
        db.add(hour)
        db.flush()
        return hour.id


def make_open_week(lab_id: int, opens_at: str = "08:00", closes_at: str = "22:00") -> None:
    """为实验室配置周一至周日相同时段的开放时间。"""
    for weekday in range(1, 8):
        make_open_hour(lab_id, weekday, opens_at, closes_at)


def make_equipment(lab_id: int | None = None, **fields) -> int:
    values = {"equipment_code": "E" + uuid4().hex[:7].upper(), "equipment_name": "数字示波器", "model": "DS1054Z",
              "category_code": "instrument", "status": EquipmentStatus.ACTIVE.value}
    values.update(fields)
    values.setdefault("lab_id", lab_id if lab_id is not None else make_lab())
    with SessionLocal.begin() as db:
        equipment = Equipment(**values)
        db.add(equipment)
        db.flush()
        return equipment.id


def make_reservation(equipment_id: int, user_id: int, start: datetime, end: datetime, **fields) -> int:
    values = {"reservation_no": "R" + uuid4().hex[:16].upper(), "request_key": uuid4().hex,
              "purpose": "课程实验"}
    values.update(fields)
    with SessionLocal.begin() as db:
        reservation = Reservation(equipment_id=equipment_id, user_id=user_id, start_at=start,
                                  end_at=end, **values)
        db.add(reservation)
        db.flush()
        return reservation.id


def make_slot(reservation_id: int, equipment_id: int, user_id: int, slot_start: datetime) -> None:
    with SessionLocal.begin() as db:
        db.add(ResSlot(reservation_id=reservation_id, slot_start=slot_start, equipment_id=equipment_id, user_id=user_id))


def make_custody(equipment_id: int, reservation_id: int, user_id: int,
                 hold_reason: str = CustodyHoldReason.IN_USE.value,
                 held_at: datetime | None = None) -> None:
    with SessionLocal.begin() as db:
        db.add(EquipmentCustody(equipment_id=equipment_id, reservation_id=reservation_id, user_id=user_id,
                                hold_reason=hold_reason, held_at=held_at or utcnow()))
