from datetime import datetime, time, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.timeutil import iso_utc, utcnow, zone
from app.models.notification import NotificationEvent
from app.models.reservation import Reservation, ResSlot
from app.models.teaching import TeachingSession
from app.services import teaching_service
from app.services.notification_dispatcher import dispatch_notification_events
from tests.factories import auth_headers, make_custody, make_equipment, make_lab, make_open_week
from tests.factories import make_reservation, make_slot, make_user


def body(reply):
    assert reply.status_code == 200, reply.text
    return reply.json()["data"]


def setup_class(client, minimum=2, *, second_session=False):
    admin, teacher, student = [make_user(role) for role in ("admin", "teacher", "student")]
    ah, th, sh = [auth_headers(client, account) for account in (admin, teacher, student)]
    day = utcnow().astimezone(zone("Asia/Shanghai")).date() + timedelta(days=2)
    start = datetime.combine(day, time(14), tzinfo=zone("Asia/Shanghai"))
    lab = make_lab()
    make_open_week(lab)
    eqs = [make_equipment(lab) for _ in range(3)]
    term = body(client.post("/api/teaching/terms", headers=ah, json={
        "name": "2027 春", "starts_on": str(day - timedelta(days=1)), "ends_on": str(day + timedelta(days=7))}))
    assignment = {"term_id": term["id"], "course": "数字电路", "teacher_id": teacher.id}
    assigned = body(client.post("/api/teaching/assignments", headers=ah, json=assignment))
    assert body(client.post("/api/teaching/assignments", headers=ah, json=assignment)) == assigned
    session = {"lab_id": lab, "category_code": "instrument", "start_at": iso_utc(start),
               "end_at": iso_utc(start + timedelta(hours=1)), "minimum": minimum}
    plan = {"assignment_id": assigned["id"], "sessions": [session]}
    if second_session:
        plan["sessions"].append({**session, "start_at": iso_utc(start + timedelta(hours=2)),
                                 "end_at": iso_utc(start + timedelta(hours=3))})
    assert client.post("/api/teaching/plans", headers=sh, json=plan).status_code == 403
    assert client.post("/api/teaching/plans", headers=th, json={
        **plan, "sessions": [{**session, "minimum": 0}]}).status_code == 400
    plan_id = body(client.post("/api/teaching/plans", headers=th, json=plan))["id"]
    assert body(client.put(f"/api/teaching/plans/{plan_id}/review", headers=ah,
                           json={"decision": "approve"}))["status"] == "approved"
    session_id = body(client.get("/api/teaching/plans", headers=th))[0]["sessions"][0]["id"]
    return ah, th, sh, student, start, eqs, session_id


def test_teaching_calendar_blocks_spare_and_crossing_reservations(client):
    ah, th, sh, _, start, eqs, _ = setup_class(client)
    other = auth_headers(client, make_user("teacher"))
    assert body(client.get("/api/teaching/plans", headers=other)) == []
    request = {"equipment_id": eqs[2], "date": str(start.date()), "start_time": "13:30",
               "end_time": "14:30", "purpose": "跨入课程", "request_key": uuid4().hex}
    for headers in (sh, th):
        blocked = client.post("/api/reservations", headers=headers, json=request)
        assert blocked.status_code == 409
        assert blocked.json()["data"]["reason"] == "teaching_restricted"
    calendar = body(client.get(f"/api/equipments/{eqs[2]}/slots", headers=sh,
                               params={"from_date": str(start.date()), "days": 1}))
    slots = {slot["start"]: slot["state"] for slot in calendar["days"][0]["slots"]}
    assert slots["14:00"] == "teaching"
    assert slots["15:00"] == "available"
    body(client.post("/api/reservations", headers=sh, json={**request, "start_time": "15:00", "end_time": "15:30"}))


def change_data(target):
    return {"start_at": iso_utc(target), "end_at": iso_utc(target + timedelta(hours=1)), "reason": "教师会议"}


@pytest.mark.parametrize("minutes", [120, 90, 150], ids=["exact", "partial-before", "partial-after"])
def test_change_blocks_same_plan_overlap_even_with_spare_capacity(client, minutes):
    _, th, _, _, start, _, session_id = setup_class(client, minimum=1, second_session=True)
    data = change_data(start + timedelta(minutes=minutes))
    for action in ("change-preview", "changes"):
        response = client.post(f"/api/teaching/sessions/{session_id}/{action}", headers=th, json=data)
        assert response.status_code == 409, response.text


@pytest.mark.parametrize("hours", [1, 3])
def test_change_allows_adjacent_sessions(client, hours):
    ah, th, _, _, start, _, session_id = setup_class(client, minimum=1, second_session=True)
    data = change_data(start + timedelta(hours=hours))
    path = f"/api/teaching/sessions/{session_id}"
    body(client.post(path + "/change-preview", headers=th, json=data))
    change = body(client.post(path + "/changes", headers=th, json=data))["id"]
    result = body(client.put(f"/api/teaching/changes/{change}/review", headers=ah, json={"decision": "approve"}))
    assert result["status"] == "approved"


def test_change_review_rechecks_plan_after_another_change_approved(client):
    ah, th, _, _, start, _, session_id = setup_class(client, minimum=1, second_session=True)
    sessions = body(client.get("/api/teaching/plans", headers=th))[0]["sessions"]
    data = change_data(start + timedelta(hours=4))
    reviews = []
    for session in sessions:
        path = f"/api/teaching/sessions/{session['id']}/changes"
        change = body(client.post(path, headers=th, json=data))["id"]
        reviews.append(f"/api/teaching/changes/{change}/review")
    approve = {"decision": "approve"}
    assert body(client.put(reviews[1], headers=ah, json=approve))["status"] == "approved"
    assert client.put(reviews[0], headers=ah, json=approve).status_code == 409
    with SessionLocal() as db:
        assert db.get(TeachingSession, session_id).start_at == start
    sessions = body(client.get("/api/teaching/plans", headers=th))[0]["sessions"]
    assert sessions[0]["changes"][0]["status"] == "pending"


def test_change_rechecks_custody_then_cancels_only_unsigned(client):
    ah, th, sh, student, start, eqs, session_id = setup_class(client, minimum=2)
    target = start + timedelta(hours=2)
    end = target + timedelta(hours=1)
    pending = make_reservation(eqs[0], student.id, target, end)
    make_slot(pending, eqs[0], student.id, target)
    signed = make_user()
    signed_id = make_reservation(eqs[1], signed.id, target - timedelta(minutes=15), end,
                                 status="in_use", checked_in_at=target - timedelta(minutes=15))
    make_custody(eqs[1], signed_id, signed.id)
    another = make_user()
    another_id = make_reservation(eqs[2], another.id, target, end, status="in_use", checked_in_at=target)
    data = {"start_at": iso_utc(target), "end_at": iso_utc(end), "reason": "教师会议"}
    path = f"/api/teaching/sessions/{session_id}"
    assert body(client.post(path + "/change-preview", headers=th, json=data))["shortage"] == 0
    change = body(client.post(path + "/changes", headers=th, json=data))["id"]
    with SessionLocal() as db:
        assert db.get(Reservation, pending).status == "pending"
    make_custody(eqs[2], another_id, another.id)
    review = f"/api/teaching/changes/{change}/review"
    assert body(client.put(review, headers=ah, json={"decision": "approve"}))["status"] == "deferred"
    with SessionLocal.begin() as db:
        from app.models.reservation import EquipmentCustody
        assert db.get(Reservation, pending).status == "pending"
        assert db.get(TeachingSession, session_id).start_at == start
        db.delete(db.get(EquipmentCustody, eqs[2]))
        db.get(Reservation, another_id).returned_at = target + timedelta(minutes=10)
        db.get(Reservation, another_id).returned_by = another.id
        db.get(Reservation, another_id).status = "completed"
    result = body(client.put(review, headers=ah, json={"decision": "approve"}))
    assert (result["status"], result["cancelled"]) == ("approved", 1)
    assert client.put(review, headers=ah, json={"decision": "approve"}).status_code == 409
    with SessionLocal() as db:
        assert db.get(Reservation, pending).status == "cancelled"
        assert "免责" in db.get(Reservation, pending).cancel_reason
        assert db.get(Reservation, signed_id).end_at == end
        assert db.get(Reservation, signed_id).status == "in_use"
        assert db.get(ResSlot, (pending, target)) is None
        assert db.get(TeachingSession, session_id).start_at == target
        assert db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_cancelled:{pending}"))
    dispatch_notification_events()
    messages = body(client.get("/api/notifications", headers=sh))["items"]
    assert any("调课" in item["content"] and "免责" in item["content"] for item in messages)


def test_teaching_handoff_and_statistics_keep_plan_separate(client, monkeypatch):
    ah, th, sh, _, start, eqs, session_id = setup_class(client)
    now = start + timedelta(minutes=15)
    monkeypatch.setattr(teaching_service, "utcnow", lambda: now)
    collect = f"/api/teaching/sessions/{session_id}/collect"
    form = {"equipment_ids": [eqs[0]]}
    assert client.post(collect, headers=sh, json=form).status_code == 403
    body(client.post(collect, headers=th, json=form))
    assert client.post(collect, headers=th, json=form).status_code == 409
    params = {"start": str(start.date()), "end": str(start.date())}
    report = body(client.get("/api/stats", headers=ah, params=params))
    assert report["totals"]["teaching_minimum"] == 2
    assert report["totals"]["teaching_collected"] == 1
    assert report["totals"]["unreturned"] == 1
    assert report["totals"]["reservations"] == 0
    assert "教学预留台次" in client.get("/api/stats/export", headers=ah, params=params).text
    assert client.get("/api/stats", headers=th, params=params).status_code == 403
    body(client.post(f"/api/teaching/sessions/{session_id}/return", headers=th,
                     json={**form, "condition": "外观异常", "needs_review": True}))
    record = body(client.get("/api/teaching/plans", headers=ah))[0]["sessions"][0]["loans"][0]
    assert record["returned_at"] and record["needs_review"]
    body(client.put(f"/api/teaching/sessions/{session_id}/loans/{record['id']}/verify", headers=ah))
    assert body(client.get("/api/stats", headers=ah, params=params))["totals"]["unreturned"] == 0


def test_m06_admin_lifecycle_and_disabled_account_cancel(client):
    admin, student = make_user("admin"), make_user()
    ah, sh = auth_headers(client, admin), auth_headers(client, student)
    prefix = "/api/admin/management"
    lab = {"lab_code": "LAB9", "lab_name": "实验九", "location": "一楼"}
    lab_id = body(client.post(prefix + "/labs", headers=ah, json=lab))["id"]
    equipment = {"equipment_code": "BOARD09", "equipment_name": "开发板", "lab_id": lab_id,
                 "category_code": "instrument"}
    eq = body(client.post(prefix + "/equipment", headers=ah, json=equipment))["id"]
    assert client.post(prefix + "/equipment", headers=ah, json=equipment).status_code == 409
    assert client.get(prefix + "/equipment", headers=sh).status_code == 403
    assert client.put(f"{prefix}/labs/{lab_id}", headers=ah, json={**lab, "is_active": False}).status_code == 409
    start = utcnow() + timedelta(days=1)
    booking = make_reservation(eq, student.id, start, start + timedelta(hours=1))
    assert client.delete(f"{prefix}/equipment/{eq}", headers=ah).status_code == 409
    disabled = body(client.put(f"{prefix}/users/{student.id}/status", headers=ah, json={"enabled": False}))
    assert disabled["cancelled"] == 1
    assert client.get("/api/reservations/my", headers=sh).status_code in (401, 403)
    with SessionLocal() as db:
        assert db.get(Reservation, booking).status == "cancelled"
    body(client.delete(f"{prefix}/equipment/{eq}", headers=ah))
    body(client.put(f"{prefix}/labs/{lab_id}", headers=ah, json={**lab, "is_active": False}))
    audits = body(client.get(prefix + "/operations", headers=ah, params={"actor_id": admin.id}))
    assert {"admin_equipment_archive", "admin_user_status"} <= {row["action"] for row in audits}



def test_excel_import_rolls_back_with_row_feedback(client):
    from base64 import b64encode
    from io import BytesIO

    from openpyxl import Workbook

    admin = auth_headers(client, make_user("admin"))
    lab_id = make_lab()
    prefix = "/api/admin/management/equipment"

    def upload(rows):
        book = Workbook()
        book.active.append(["equipment_code", "equipment_name", "lab_id", "category_code", "model"])
        for row in rows:
            book.active.append(row)
        data = BytesIO()
        book.save(data)
        return client.post(prefix + "/import", headers=admin, json={
            "content": b64encode(data.getvalue()).decode("ascii")})

    device = ["IMP09", "导入设备", lab_id, "instrument", "MODEL"]
    rejected = upload([device, device])
    assert rejected.status_code == 400
    assert rejected.json()["data"]["errors"][0]["row"] == 3
    assert body(client.get(prefix, headers=admin, params={"keyword": "IMP09"})) == []
    assert body(upload([device]))["imported"] == 1
    assert body(client.get(prefix, headers=admin, params={"keyword": "IMP09"}))[0]["equipment_code"] == "IMP09"



def test_overdue_review_notifies_admin_once(client):
    from app.services.notification_dispatcher import scan_overdue_reviews

    admin = auth_headers(client, make_user("admin"))
    student = make_user()
    eq = make_equipment()
    now = utcnow()
    start = now + timedelta(days=1)
    make_reservation(eq, student.id, start, start + timedelta(hours=1),
                     created_at=now - timedelta(days=10))
    assert scan_overdue_reviews(now) == 1
    assert scan_overdue_reviews(now) == 0
    dispatch_notification_events(now)
    messages = body(client.get("/api/notifications", headers=admin))["items"]
    assert sum(item["title"] == "预约审批超时" for item in messages) == 1


def test_whole_plan_is_deferred_when_overlapping_course_reduces_capacity(client):
    ah, _, _, _, start, eqs, first_session = setup_class(client)
    second = make_user("teacher")
    th = auth_headers(client, second)
    term = body(client.get("/api/teaching/terms", headers=ah))[0]
    assignment = body(client.post("/api/teaching/assignments", headers=ah,
                                  json={"term_id": term["id"], "course": "并行实验课", "teacher_id": second.id}))
    with SessionLocal() as db:
        lab_id = db.get(TeachingSession, first_session).lab_id
    session = {"lab_id": lab_id, "category_code": "instrument", "minimum": 2}
    sessions = [
        {**session, "start_at": iso_utc(start + timedelta(hours=2)), "end_at": iso_utc(start + timedelta(hours=3))},
        {**session, "start_at": iso_utc(start), "end_at": iso_utc(start + timedelta(hours=1))},
    ]
    key = body(client.post("/api/teaching/plans", headers=th,
                           json={"assignment_id": assignment["id"], "sessions": sessions}))["id"]
    result = body(client.put(f"/api/teaching/plans/{key}/review", headers=ah, json={"decision": "approve"}))
    assert result["status"] == "deferred"
    assert sorted(check["shortage"] for check in result["checks"]) == [0, 1]
    slots = body(client.get(f"/api/equipments/{eqs[2]}/slots", headers=th,
                            params={"from_date": str(start.date()), "days": 1}))
    states = {slot["start"]: slot["state"] for slot in slots["days"][0]["slots"]}
    assert states["14:00"] == "teaching" and states["16:00"] == "available"
