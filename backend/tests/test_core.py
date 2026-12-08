"""M01 回归与地基行为：统一信封、令牌安全、500 日志、禁用原因、事务边界与请求 ID。"""

import base64
import json
import logging

import jwt as pyjwt
from fastapi import Depends
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.core.database import SessionLocal, begin_write, get_db
from app.core.logging import REQUEST_ID_HEADER
from app.core.response import response
from app.main import app
from app.models.entities import DictionaryItem, User
from app.models.enums import DICT_SEED, AccountStatus
from app.services.user_service import initialize
from tests.factories import auth_headers, make_user


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _payload(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def _envelope(reply):
    body = reply.json()
    assert set(body) == {"code", "message", "data"}
    assert body["code"] == reply.status_code
    return body


def test_health_and_error_envelopes(client):
    health = client.get("/api/health")
    assert health.status_code == 200 and health.json()["data"]["status"] == "ok"
    assert _envelope(client.get("/api/does-not-exist"))["code"] == 404
    assert _envelope(client.get("/api/auth/login"))["code"] == 405
    assert client.get("/api/labs").status_code == 401
    assert client.get("/api/equipments").status_code == 401


def test_request_id_is_echoed_or_generated(client):
    reply = client.get("/api/health", headers={REQUEST_ID_HEADER: "test-request-123"})
    assert reply.headers[REQUEST_ID_HEADER] == "test-request-123"
    generated = client.get("/api/health").headers[REQUEST_ID_HEADER]
    assert len(generated) == 32 and int(generated, 16) >= 0


def test_tampered_and_unsigned_tokens_are_rejected(client):
    account = make_user()
    headers = auth_headers(client, account)
    token = headers["Authorization"].split()[1]
    header, payload, signature = token.split(".")
    forged = _payload(token)
    forged["role"] = "admin"
    tampered = client.get("/api/users/me", headers={
        "Authorization": f"Bearer {header}.{_b64url(json.dumps(forged).encode())}.{signature}",
    })
    assert tampered.status_code == 401
    unsigned = f"{_b64url(json.dumps({'alg': 'none', 'typ': 'JWT'}).encode())}.{payload}."
    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401
    wrong_secret = pyjwt.encode(_payload(token), "not-the-secret-and-at-least-32-bytes-long", algorithm="HS256")
    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {wrong_secret}"}).status_code == 401
    assert client.get("/api/users/me", headers=headers).status_code == 200


def test_unhandled_exception_returns_500_and_logs_traceback_without_token(client, caplog):
    account = make_user()
    headers = auth_headers(client, account)
    token = headers["Authorization"].split()[1]

    def boom() -> dict:
        raise RuntimeError("boom-sentinel")

    route = APIRoute("/api/__boom", boom, methods=["GET"])
    app.router.routes.append(route)
    try:
        raw_client = TestClient(app, raise_server_exceptions=False)
        req_id = "req-500-trace-check"
        with caplog.at_level(logging.INFO, logger="smartlab"):
            reply = raw_client.get("/api/__boom", headers={**headers, "X-Request-Id": req_id})
    finally:
        app.router.routes.remove(route)
    body = _envelope(reply)
    assert reply.status_code == 500 and body["data"] is None
    assert reply.headers.get("X-Request-Id") == req_id
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert errors and all(record.exc_info for record in errors)
    assert all(getattr(record, "request_id", None) == req_id for record in errors)
    access_logs = [record for record in caplog.records if record.levelno == logging.INFO and "/api/__boom" in record.getMessage()]
    assert access_logs and all(getattr(record, "request_id", None) == req_id for record in access_logs)
    assert "Unhandled exception" in caplog.text and "Traceback" in caplog.text
    assert token not in caplog.text and "Bearer" not in caplog.text


def test_disabled_account_returns_machine_readable_reason(client):
    account = make_user()
    headers = auth_headers(client, account)
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.id == account.id).values(status=AccountStatus.DISABLED.value))
    reply = client.post("/api/auth/login", json=account.login_form)
    assert reply.status_code == 403
    assert reply.json()["data"] == {"reason": "account_disabled"}
    me = client.get("/api/users/me", headers=headers)
    assert me.status_code == 403 and me.json()["data"] == {"reason": "account_disabled"}


def test_get_db_rolls_back_and_never_commits_implicitly(client):
    account = make_user()
    headers = auth_headers(client, account)

    def rename(db=Depends(get_db)) -> dict:
        db.execute(update(User).where(User.id == account.id).values(name="不应持久化"))
        return response({"ok": True})

    route = APIRoute("/api/__rename", rename, methods=["POST"])
    app.router.routes.append(route)
    try:
        reply = client.post("/api/__rename", headers=headers)
    finally:
        app.router.routes.remove(route)
    assert reply.status_code == 200 and reply.json()["data"] == {"ok": True}
    with SessionLocal() as db:
        assert db.get(User, account.id).name == "测试用户"


def test_begin_write_requires_a_fresh_transaction():
    with SessionLocal() as db:
        db.execute(select(User.id).limit(1)).all()
        try:
            begin_write(db)
        except RuntimeError as error:
            assert "begin_write" in str(error)
        else:
            raise AssertionError("begin_write must refuse a session that already started a transaction")
        db.rollback()
        begin_write(db)
        assert db.connection().connection.dbapi_connection.in_transaction
        db.rollback()


def test_dictionary_seed_is_idempotent():
    initialize()
    with SessionLocal() as db:
        before = db.scalar(select(func.count()).select_from(DictionaryItem))
    initialize()
    with SessionLocal() as db:
        after = db.scalar(select(func.count()).select_from(DictionaryItem))
        roles = db.scalars(select(DictionaryItem).where(DictionaryItem.type == "role")
                           .order_by(DictionaryItem.sort_order)).all()
        categories = db.scalars(select(DictionaryItem).where(DictionaryItem.type == "equipment_category")
                                .order_by(DictionaryItem.sort_order)).all()
    assert after == before == len(DICT_SEED)
    assert [(role.code, role.sort_order) for role in roles] == [("student", 10), ("teacher", 20), ("admin", 30)]
    assert [item.code for item in categories] == ["computer", "network", "embedded", "instrument", "other"]


def test_m01_smoke_with_factories(client):
    account = make_user("teacher")
    headers = auth_headers(client, account)
    me = client.get("/api/users/me", headers=headers)
    assert me.status_code == 200 and me.json()["data"]["id"] == account.id
    assert me.headers["X-SmartLab-Token"]
    reply = client.put("/api/users/me", headers=headers, json={
        "phone": "13900139000", "college": "工程学院", "major": "计算机科学",
    })
    assert reply.status_code == 200 and reply.json()["data"]["phone"] == "13900139000"
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/users/me", headers=headers).status_code == 401


def test_concurrent_authenticated_requests_do_not_trigger_sqlite_lock_upgrade(client):
    from concurrent.futures import ThreadPoolExecutor

    account = make_user("student")
    headers = auth_headers(client, account)

    def hit(_index: int) -> int:
        return client.get("/api/labs", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(hit, range(12)))
    assert statuses == [200] * 12
