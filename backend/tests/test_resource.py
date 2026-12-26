"""M02 接口测试：可见性、筛选/转义/分页、display_status、详情、时段日历、seed 幂等与 SQL/ORM 静态一致性。"""

import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import PrimaryKeyConstraint, UniqueConstraint, func, select

from app.core.database import Base, SessionLocal
from app.core.timeutil import UTC, local_date, utcnow
from app.models.entities import DictionaryItem
from app.models.enums import DICT_SEED, CustodyHoldReason, EquipmentStatus
from app.models.resource import Dept, Equipment, Lab, LabOpenHour
from app.seed_demo import LABS, seed
from tests.factories import (auth_headers, make_custody, make_equipment, make_lab, make_open_hour,
                             make_reservation, make_slot, make_user)

SH = ZoneInfo("Asia/Shanghai")
SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "smartlab_schema_mysql80.sql"
LIST_FIELDS = {"id", "equipment_code", "equipment_name", "model", "category_code", "category_name", "lab",
               "display_status", "reservable", "suspend_reason"}


def _slot_start_utc(day: date, hhmm: str, tz=SH) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), tzinfo=tz).astimezone(UTC)


def _window() -> tuple[date, date, date]:
    today = local_date(utcnow(), SH)
    return today, today + timedelta(days=1), today + timedelta(days=14)


def _next_weekday(day: date, weekday: int) -> date:
    return day + timedelta(days=(weekday - day.isoweekday()) % 7)


def _reserve_slot(equipment_id: int, user_id: int, start: datetime) -> None:
    reservation_id = make_reservation(equipment_id, user_id, start, start + timedelta(minutes=30))
    make_slot(reservation_id, equipment_id, user_id, start)


def _reserve_current_slot(equipment_id: int, user_id: int) -> None:
    """占用当前以及下一个 30 分钟槽，避免用例跨越槽边界时抖动。"""
    now = utcnow()
    start = now.replace(minute=now.minute - now.minute % 30, second=0, microsecond=0)
    _reserve_slot(equipment_id, user_id, start)
    _reserve_slot(equipment_id, user_id, start + timedelta(minutes=30))


def _slots(client, headers, equipment_id: int, **params) -> dict:
    reply = client.get(f"/api/equipments/{equipment_id}/slots", headers=headers, params=params)
    assert reply.status_code == 200, reply.text
    return reply.json()["data"]


def test_labs_and_categories_follow_visibility(client):
    student_headers = auth_headers(client, make_user())
    admin_headers = auth_headers(client, make_user("admin"))
    active = make_lab(lab_code="LAB-A", lab_name="实验室 A", location="A101")
    inactive = make_lab(lab_code="LAB-B", lab_name="实验室 B", is_active=False)
    make_equipment(active)
    make_equipment(active)
    make_equipment(active, status=EquipmentStatus.DISABLED.value)
    make_equipment(active, archived_at=utcnow())
    make_equipment(inactive)

    data = client.get("/api/labs", headers=student_headers).json()["data"]
    assert [item["id"] for item in data["items"]] == [active]
    assert data["items"][0] == {"id": active, "lab_code": "LAB-A", "lab_name": "实验室 A", "location": "A101",
                                "time_zone": "Asia/Shanghai", "is_active": True, "equipment_count": 2}
    assert [item["code"] for item in data["categories"]] == ["computer", "network", "embedded", "instrument", "other"]
    assert {"code": "computer", "name": "计算机"} in data["categories"]

    admin_data = client.get("/api/labs", headers=admin_headers).json()["data"]
    assert [(item["id"], item["is_active"], item["equipment_count"]) for item in admin_data["items"]] == [
        (active, True, 3), (inactive, False, 1),
    ]


def test_equipment_list_filters_escape_and_pagination(client):
    headers = auth_headers(client, make_user())
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab(lab_code="LAB-L")
    other = make_lab(lab_code="LAB-O")
    ids = [make_equipment(lab, equipment_name=f"示波器 {index:02d}") for index in range(12)]
    percent = make_equipment(lab, equipment_name="100%纯度的信号发生器")
    underscore = make_equipment(lab, equipment_name="under_score 设备", category_code="other")
    disabled = make_equipment(lab, equipment_name="停用设备", status=EquipmentStatus.DISABLED.value)
    make_equipment(lab, equipment_name="归档设备", archived_at=utcnow())
    make_equipment(other, equipment_name="其他实验室设备")

    page1 = client.get("/api/equipments", headers=headers, params={"lab_id": lab}).json()["data"]
    assert (page1["total"], page1["page"], page1["page_size"]) == (14, 1, 10)
    assert [item["id"] for item in page1["items"]] == ids[:10]
    page2 = client.get("/api/equipments", headers=headers, params={"lab_id": lab, "page": 2}).json()["data"]
    assert [item["id"] for item in page2["items"]] == ids[10:] + [percent, underscore]
    assert set(page1["items"][0]) == LIST_FIELDS
    assert page1["items"][0]["lab"] == {"id": lab, "lab_name": "软件工程实验室"}
    assert page1["items"][0]["category_name"] == "仪器仪表"

    def search(**params) -> list[int]:
        params.setdefault("page_size", 20)
        page = client.get("/api/equipments", headers=headers, params=params).json()["data"]
        return [item["id"] for item in page["items"]]

    assert search(keyword="示波器") == ids
    assert search(keyword="%") == [percent]
    assert search(keyword="_") == [underscore]
    assert search(keyword="纯度") == [percent]
    assert search(category="other", lab_id=lab) == [underscore]
    assert len(search(lab_id=other)) == 1
    assert search(lab_id=999999) == []
    assert search(keyword="示波器", page_size=10) == ids[:10]
    # 非管理员传入管理员专用参数时被忽略
    assert search(lab_id=lab, include_archived="true", status="disabled") == ids + [percent, underscore]

    admin_page = client.get("/api/equipments", headers=admin_headers,
                            params={"lab_id": lab, "page_size": 20, "include_archived": "true"}).json()["data"]
    assert admin_page["total"] == 16
    disabled_page = client.get("/api/equipments", headers=admin_headers,
                               params={"lab_id": lab, "status": "disabled"}).json()["data"]
    assert [item["id"] for item in disabled_page["items"]] == [disabled]
    maintenance_page = client.get("/api/equipments", headers=admin_headers,
                                  params={"lab_id": lab, "status": "maintenance"}).json()["data"]
    assert maintenance_page["total"] == 0
    for bad in ({"page_size": 30}, {"page": 0}, {"keyword": "x" * 31}):
        assert client.get("/api/equipments", headers=headers, params=bad).status_code == 400


def test_display_status_and_reservable(client):
    student_headers = auth_headers(client, make_user())
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    holder = make_user()
    idle = make_equipment(lab)
    maintenance = make_equipment(lab, status=EquipmentStatus.MAINTENANCE.value)
    disabled = make_equipment(lab, status=EquipmentStatus.DISABLED.value)
    in_use = make_equipment(lab)
    overdue = make_equipment(lab)
    pending = make_equipment(lab)
    both = make_equipment(lab, status=EquipmentStatus.MAINTENANCE.value)
    reserved = make_equipment(lab)
    now = utcnow()
    for equipment_id, reason in ((in_use, CustodyHoldReason.IN_USE.value), (overdue, CustodyHoldReason.OVERDUE.value),
                                 (pending, CustodyHoldReason.ADMIN_PENDING.value), (both, CustodyHoldReason.OVERDUE.value)):
        reservation_id = make_reservation(equipment_id, holder.id, now, now + timedelta(hours=1))
        make_custody(equipment_id, reservation_id, holder.id, reason)
    _reserve_current_slot(reserved, holder.id)

    def statuses(headers):
        page = client.get("/api/equipments", headers=headers, params={"page_size": 20}).json()["data"]
        return {item["id"]: (item["display_status"], item["reservable"], item["suspend_reason"])
                for item in page["items"]}

    student = statuses(student_headers)
    assert set(student) == {idle, maintenance, in_use, overdue, pending, both, reserved}
    assert student[idle] == ("idle", True, None)
    assert student[maintenance] == ("maintenance", False, None)
    assert student[in_use] == ("in_use", True, None)
    assert student[overdue] == ("in_use", False, "overdue")
    assert student[pending] == ("in_use", False, "admin_pending")
    assert student[both] == ("maintenance", False, None)
    assert student[reserved] == ("reserved", True, None)
    admin = statuses(admin_headers)
    assert admin[disabled] == ("disabled", False, None)


def test_equipment_detail(client):
    student_headers = auth_headers(client, make_user())
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab(lab_code="LAB-D")
    make_open_hour(lab, 1, "08:00", "10:00")
    make_open_hour(lab, 1, "14:00", "16:00")
    make_open_hour(lab, 5, "08:30", "12:00")
    equipment = make_equipment(lab, specifications="带宽 50MHz", usage_note="用于信号测量", safety_note="防止过压输入")
    archived = make_equipment(lab, archived_at=utcnow())

    data = client.get(f"/api/equipments/{equipment}", headers=student_headers).json()["data"]
    assert data["open_hours"] == [
        {"weekday": 1, "opens_at": "08:00", "closes_at": "10:00"},
        {"weekday": 1, "opens_at": "14:00", "closes_at": "16:00"},
        {"weekday": 5, "opens_at": "08:30", "closes_at": "12:00"},
    ]
    assert (data["specifications"], data["usage_note"], data["safety_note"], data["status"]) == (
        "带宽 50MHz", "用于信号测量", "防止过压输入", "active",
    )
    assert data["display_status"] == "idle" and data["reservable"] is True
    assert data["lab"] == {"id": lab, "lab_name": "软件工程实验室"}
    assert LIST_FIELDS | {"specifications", "usage_note", "safety_note", "status", "open_hours"} == set(data)

    missing = client.get("/api/equipments/999999", headers=student_headers)
    assert missing.status_code == 404 and missing.json()["data"] == {"reason": "equipment_not_found"}
    assert client.get(f"/api/equipments/{archived}", headers=student_headers).status_code == 404
    assert client.get(f"/api/equipments/{archived}", headers=admin_headers).status_code == 200
    assert client.get(f"/api/equipments/{archived}").status_code == 401


def test_slots_calendar_grid_window_and_states(client):
    headers = auth_headers(client, make_user())
    lab = make_lab(time_zone="Asia/Shanghai")
    for weekday in range(1, 8):
        make_open_hour(lab, weekday, "08:00", "10:00")
    make_open_hour(lab, 3, "14:00", "15:00")
    equipment = make_equipment(lab)
    closed_equipment = make_equipment(make_lab(time_zone="Asia/Shanghai"))
    today, window_start, window_end = _window()
    monday = _next_weekday(window_start, 1)

    data = _slots(client, headers, equipment, from_date=monday.isoformat(), days=14)
    assert data["time_zone"] == "Asia/Shanghai"
    assert data["booking_window"] == {"from": window_start.isoformat(), "to": window_end.isoformat()}
    assert [day["date"] for day in data["days"]] == [(monday + timedelta(days=offset)).isoformat() for offset in range(14)]
    mon, wed, sun = data["days"][0], data["days"][2], data["days"][6]
    assert (mon["weekday"], mon["open"]) == (1, True)
    assert [(s["start"], s["end"]) for s in mon["slots"]] == [
        ("08:00", "08:30"), ("08:30", "09:00"), ("09:00", "09:30"), ("09:30", "10:00"),
    ]
    assert {s["state"] for s in mon["slots"]} == {"available"}
    assert [(s["start"], s["end"]) for s in wed["slots"]][-2:] == [("14:00", "14:30"), ("14:30", "15:00")]
    assert (sun["weekday"], sun["open"]) == (7, True)
    closed = _slots(client, headers, closed_equipment, from_date=monday.isoformat(), days=1)["days"][0]
    assert closed == {"date": monday.isoformat(), "weekday": 1, "open": False, "slots": []}

    holder = make_user()
    _reserve_slot(equipment, holder.id, _slot_start_utc(monday, "08:00"))
    data = _slots(client, headers, equipment, from_date=monday.isoformat(), days=1)
    assert [s["state"] for s in data["days"][0]["slots"]] == ["occupied", "available", "available", "available"]
    assert all(set(slot) == {"start", "end", "state"} for day in data["days"] for slot in day["slots"])

    default = _slots(client, headers, equipment)
    assert len(default["days"]) == 14
    assert (default["days"][0]["date"], default["days"][-1]["date"]) == (window_start.isoformat(), window_end.isoformat())

    past = _slots(client, headers, equipment, from_date=(today - timedelta(days=3)).isoformat(), days=1)
    assert {s["state"] for s in past["days"][0]["slots"]} == {"past"}
    today_slots = _slots(client, headers, equipment, from_date=today.isoformat(), days=1)
    assert {s["state"] for s in today_slots["days"][0]["slots"]} <= {"past", "out_of_window"}
    future = _slots(client, headers, equipment, from_date=(window_end + timedelta(days=1)).isoformat(), days=1)
    assert {s["state"] for s in future["days"][0]["slots"]} == {"out_of_window"}

    for days in (0, 15):
        reply = client.get(f"/api/equipments/{equipment}/slots", headers=headers, params={"days": days})
        assert reply.status_code == 400 and reply.json()["data"] == {"reason": "days_out_of_range"}
    reply = client.get(f"/api/equipments/{equipment}/slots", headers=headers, params={"from_date": "2026-13-40"})
    assert reply.status_code == 400 and reply.json()["data"] == {"reason": "invalid_from_date"}
    reply = client.get("/api/equipments/999999/slots", headers=headers)
    assert reply.status_code == 404 and reply.json()["data"] == {"reason": "equipment_not_found"}


def test_slots_suspended_for_maintenance_and_overdue(client):
    headers = auth_headers(client, make_user())
    lab = make_lab()
    for weekday in range(1, 8):
        make_open_hour(lab, weekday, "08:00", "10:00")
    maintenance = make_equipment(lab, status=EquipmentStatus.MAINTENANCE.value)
    overdue = make_equipment(lab)
    normal = make_equipment(lab)
    holder = make_user()
    now = utcnow()
    reservation_id = make_reservation(overdue, holder.id, now, now + timedelta(hours=1))
    make_custody(overdue, reservation_id, holder.id, CustodyHoldReason.OVERDUE.value)
    _, window_start, _ = _window()
    for equipment_id in (maintenance, overdue):
        data = _slots(client, headers, equipment_id, from_date=window_start.isoformat(), days=1)
        assert {s["state"] for s in data["days"][0]["slots"]} == {"suspended"}
    data = _slots(client, headers, normal, from_date=window_start.isoformat(), days=1)
    assert {s["state"] for s in data["days"][0]["slots"]} == {"available"}


def test_slots_convert_lab_time_zone_to_utc(client):
    kolkata = ZoneInfo("Asia/Kolkata")
    headers = auth_headers(client, make_user())
    lab = make_lab(time_zone="Asia/Kolkata")
    for weekday in range(1, 8):
        make_open_hour(lab, weekday, "08:00", "09:00")
    equipment = make_equipment(lab)
    _, window_start, _ = _window()
    day = _next_weekday(window_start, 2)
    holder = make_user()
    _reserve_slot(equipment, holder.id, _slot_start_utc(day, "08:00", kolkata))
    assert _slot_start_utc(day, "08:00", kolkata).strftime("%H:%M") == "02:30"
    data = _slots(client, headers, equipment, from_date=day.isoformat(), days=1)
    assert data["time_zone"] == "Asia/Kolkata"
    assert [(s["start"], s["end"], s["state"]) for s in data["days"][0]["slots"]] == [
        ("08:00", "08:30", "occupied"), ("08:30", "09:00", "available"),
    ]


def test_seed_demo_is_idempotent(client):
    first = seed()

    def counts() -> dict[str, int]:
        with SessionLocal() as db:
            return {table.__tablename__: db.scalar(select(func.count()).select_from(table))
                    for table in (Dept, Lab, LabOpenHour, Equipment, DictionaryItem)}

    before = counts()
    second = seed()
    assert all(value == 0 for value in second.values())
    assert counts() == before
    assert (first["labs"], first["equipment"], first["dept"]) == (4, 12, 1)
    assert before["t_lab"] == 4 and before["t_equipment"] == 12 and before["t_dept"] == 1
    assert before["t_lab_open_hour"] == sum(len(spec.hours) for spec in LABS)
    assert before["t_dict"] == len(DICT_SEED)


def test_sql_script_matches_orm_metadata():
    sql = SQL_PATH.read_text(encoding="utf-8")
    tables = {}
    for match in re.finditer(r"CREATE TABLE (\w+) \((.*?)\n\) ENGINE", sql, re.S):
        name, body = match.group(1), match.group(2)
        columns = set(re.findall(r"^  ([a-z_]+) [A-Z]", body, re.M))
        uniques = {tuple(c.strip() for c in cols.split(",")) for cols in re.findall(r"UNIQUE KEY \w+ \(([^)]*)\)", body)}
        primary = re.search(r"PRIMARY KEY \(([^)]*)\)", body)
        if primary:
            uniques.add(tuple(c.strip() for c in primary.group(1).split(",")))
        inline = re.search(r"^  ([a-z_]+) [A-Z][^\n]*PRIMARY KEY", body, re.M)
        if inline:
            uniques.add((inline.group(1),))
        tables[name] = (columns, uniques)
    assert set(tables) == set(Base.metadata.tables) | {"t_password_reset"}
    for name in ("t_dept", "t_lab", "t_lab_open_hour", "t_equipment", "t_reservation", "t_res_slot",
                 "t_equipment_custody", "t_approval_log", "t_violation", "t_notification",
                 "t_teaching_term", "t_teaching_assignment", "t_teaching_plan",
                 "t_teaching_session", "t_teaching_change", "t_teaching_loan"):
        table = Base.metadata.tables[name]
        columns, uniques = tables[name]
        assert set(table.columns.keys()) == columns, name
        orm_uniques = {tuple(column.name for column in constraint.columns) for constraint in table.constraints
                       if isinstance(constraint, (PrimaryKeyConstraint, UniqueConstraint))}
        assert orm_uniques == uniques, name
    for name in ("t_user", "t_dict", "t_auth_session", "t_operation_log"):
        assert set(Base.metadata.tables[name].columns.keys()) <= tables[name][0], name
    seed_sql = sql.split("INSERT INTO t_dict", 1)[1]
    assert re.findall(r"\('(\w+)', '(\w+)', '([^']+)', (\d+)\)", seed_sql) == [
        (dict_type, code, dict_name, str(order)) for dict_type, code, dict_name, order in DICT_SEED
    ]


def test_approval_and_violation_tables_match_sql_metadata():
    """M04：t_approval_log / t_violation 的列、唯一键、索引与 CHECK 约束在 SQL 与 ORM 两侧一致。"""
    sql = SQL_PATH.read_text(encoding="utf-8")
    approval = re.search(r"CREATE TABLE t_approval_log \((.*?)\n\) ENGINE", sql, re.S)
    violation = re.search(r"CREATE TABLE t_violation \((.*?)\n\) ENGINE", sql, re.S)
    assert approval and violation, "SQL 脚本缺少审批/违约表"
    approval_body, violation_body = approval.group(1), violation.group(1)
    approval_table = Base.metadata.tables["t_approval_log"]
    violation_table = Base.metadata.tables["t_violation"]
    assert set(approval_table.columns.keys()) == set(re.findall(r"^  ([a-z_]+) [A-Z]", approval_body, re.M))
    assert set(violation_table.columns.keys()) == set(re.findall(r"^  ([a-z_]+) [A-Z]", violation_body, re.M))
    for name in ("uq_approval_res", "ix_approval_date", "fk_approval_res", "fk_approval_user",
                 "ck_approval_decision", "ck_approval_opinion"):
        assert name in approval_body
    for name in ("uq_violation_res_type", "ix_violation_time_status", "fk_violation_res",
                 "fk_violation_resolver", "ck_violation_type", "ck_violation_status"):
        assert name in violation_body

    def constraint_names(table):
        names = {getattr(constraint, "name", None) for constraint in table.constraints}
        return names | {index.name for index in table.indexes}

    assert {"uq_approval_res", "ix_approval_date", "ck_approval_decision", "ck_approval_opinion"} \
        <= constraint_names(approval_table)
    assert {"uq_violation_res_type", "ix_violation_time_status", "ck_violation_type", "ck_violation_status"} \
        <= constraint_names(violation_table)


def test_int64_overflow_and_extreme_from_date_return_400(client):
    headers = auth_headers(client, make_user())
    lab = make_lab(lab_code="LAB-BOUND")
    eq = make_equipment(lab, equipment_name="边界校验设备")
    huge = (1 << 63) + 10

    assert client.get(f"/api/equipments/{huge}", headers=headers).status_code == 400
    assert client.get("/api/equipments", headers=headers, params={"lab_id": huge}).status_code == 400
    assert client.get("/api/equipments", headers=headers, params={"page": 100001}).status_code == 400

    for bad_date in ("0001-01-01", "9999-12-31", "20261210", "2026-W50-1"):
        res = client.get(f"/api/equipments/{eq}/slots", headers=headers, params={"from_date": bad_date})
        assert res.status_code == 400 and res.json()["data"] == {"reason": "invalid_from_date"}
        assert res.json()["data"]["reason"] == "invalid_from_date"


def test_admin_archived_and_inactive_lab_equipment_are_not_reservable(client):
    admin_headers = auth_headers(client, make_user("admin"))
    active_lab = make_lab(lab_code="LAB-ACT", is_active=True)
    inactive_lab = make_lab(lab_code="LAB-OFF", is_active=False)
    for wd in range(1, 8):
        make_open_hour(inactive_lab, wd, "09:00", "11:00")
    archived_eq = make_equipment(active_lab, equipment_name="已归档设备", archived_at=utcnow())
    inactive_lab_eq = make_equipment(inactive_lab, equipment_name="停用实验室设备")

    res_archived = client.get(f"/api/equipments/{archived_eq}", headers=admin_headers)
    assert res_archived.status_code == 200
    d1 = res_archived.json()["data"]
    assert d1["reservable"] is False and d1["suspend_reason"] == "archived"

    res_inactive = client.get(f"/api/equipments/{inactive_lab_eq}", headers=admin_headers)
    assert res_inactive.status_code == 200
    d2 = res_inactive.json()["data"]
    assert d2["reservable"] is False and d2["suspend_reason"] == "lab_inactive"

    slots_res = client.get(f"/api/equipments/{inactive_lab_eq}/slots", headers=admin_headers, params={"days": 2})
    assert slots_res.status_code == 200
    open_slots = [s["state"] for day in slots_res.json()["data"]["days"] for s in day["slots"]]
    assert open_slots and all(state == "suspended" for state in open_slots)
