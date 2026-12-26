"""测试引导：在任何 app 导入之前把数据库指向临时目录，并保证每个用例相互隔离。"""

import os
import secrets
import shutil
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEV_DATABASE = BACKEND_DIR / "data" / "smartlab.sqlite3"

_TEMP_DIR = Path(tempfile.mkdtemp(prefix="smartlab-tests-"))
os.environ["SMARTLAB_DB_URL"] = "sqlite:///" + (_TEMP_DIR / "smartlab-test.sqlite3").as_posix()
os.environ.setdefault("SMARTLAB_JWT_SECRET", secrets.token_urlsafe(48))
# 测试进程禁用后台违约扫描循环；超时结算经服务函数与 CLI 显式触发。
os.environ["SMARTLAB_SCHEDULER"] = "0"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.user_service import initialize  # noqa: E402

# 按外键依赖自子向父清理；t_dict 为参考数据，保留。
TABLES_TO_CLEAR = (
    "t_teaching_loan", "t_teaching_change", "t_teaching_session", "t_teaching_plan",
    "t_teaching_assignment", "t_teaching_term",
    "t_notification", "t_notification_event", "t_violation", "t_approval_log", "t_res_slot",
    "t_equipment_custody", "t_reservation", "t_auth_session", "t_operation_log", "t_equipment",
    "t_lab_open_hour", "t_lab", "t_dept", "t_user",
)


def _dev_database_fingerprint():
    if not DEV_DATABASE.exists():
        return None
    stat = DEV_DATABASE.stat()
    return stat.st_size, stat.st_mtime_ns


@pytest.fixture(scope="session", autouse=True)
def _bootstrap_test_database():
    test_database = engine.url.database
    assert test_database and Path(test_database).resolve() != DEV_DATABASE.resolve()
    assert Path(test_database).resolve().is_relative_to(_TEMP_DIR.resolve())
    fingerprint = _dev_database_fingerprint()
    initialize()
    yield
    engine.dispose()
    shutil.rmtree(_TEMP_DIR, ignore_errors=True)
    assert _dev_database_fingerprint() == fingerprint, "测试不得写入 backend/data/smartlab.sqlite3"


@pytest.fixture(scope="session")
def client(_bootstrap_test_database):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _isolated_database():
    yield
    with engine.begin() as conn:
        for table in TABLES_TO_CLEAR:
            conn.execute(text(f"DELETE FROM {table}"))
