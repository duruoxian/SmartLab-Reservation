"""开发环境演示数据：院系、实验室、开放时段与设备（幂等，可重复执行）。

用法（在 backend/ 下）：python -m app.seed_demo [--with-accounts]
--with-accounts 额外创建演示账号 demoadmin / demoteacher / demostudent，密码 Demo1234，仅限本地开发。
"""

import argparse
from datetime import time
from typing import NamedTuple

from sqlalchemy import select

from app.core.config import DB_MODE
from app.core.database import SessionLocal, begin_write
from app.core.security import ADMIN, STUDENT, TEACHER
from app.core.timeutil import DEFAULT_TIME_ZONE
from app.models.resource import Dept, Equipment, Lab, LabOpenHour
from app.models.schemas import NewAccount
from app.repos import user_repo
from app.services.user_service import create_account, initialize

DEMO_PASSWORD = "Demo1234"
DEPT_CODE, DEPT_NAME = "D-IE", "信息工程学院"
WEEKDAYS = tuple(range(1, 6))
ALL_DAYS = tuple(range(1, 8))


class LabSeed(NamedTuple):
    code: str
    name: str
    location: str
    active: bool
    hours: tuple[tuple[int, str, str], ...]


LABS = (
    LabSeed("LAB-SE-101", "软件工程实验室一", "工科楼 A101", True,
            hours=((1, "08:00", "22:00"), (2, "08:00", "22:00"), (3, "08:00", "22:00"),
                   (4, "08:00", "22:00"), (5, "08:00", "22:00"), (6, "09:00", "18:00"), (7, "09:00", "18:00"))),
    LabSeed("LAB-SE-102", "软件工程实验室二", "工科楼 A102", True,
            hours=tuple((day, "08:00", "22:00") for day in WEEKDAYS)),
    LabSeed("LAB-NET-201", "网络工程实验室", "工科楼 B201", True,
            hours=tuple((day, "08:30", "17:30") for day in WEEKDAYS)),
    LabSeed("LAB-EMB-301", "嵌入式系统实验室", "工科楼 C301", False,
            hours=tuple((day, "08:00", "21:30") for day in ALL_DAYS)),
)

# (编号, 名称, 型号, 实验室编码, 类别, 技术参数, 用途说明, 安全须知, 状态)
EQUIPMENT = (
    ("EQ-SE-0001", "高性能图形工作站", "ThinkStation P3", "LAB-SE-101", "computer",
     "i7-13700 / 32GB / RTX 4070", "编译、性能测试与图形开发", "禁止私自拆卸硬件", "active"),
    ("EQ-SE-0002", "高性能图形工作站", "ThinkStation P3", "LAB-SE-101", "computer",
     "i7-13700 / 32GB / RTX 4070", "编译、性能测试与图形开发", "禁止私自拆卸硬件", "active"),
    ("EQ-SE-0003", "便携式投影仪", "EB-X51", "LAB-SE-101", "other",
     "XGA 3LCD 3800 流明", "小组展示与答辩", "轻拿轻放，使用后归位", "active"),
    ("EQ-SE-0004", "4K 显示器", "U2723QE", "LAB-SE-102", "computer",
     "27 英寸 4K IPS", "多屏开发与设计评审", None, "active"),
    ("EQ-SE-0005", "数字示波器", "DS1054Z", "LAB-SE-102", "instrument",
     "50MHz 4 通道", "信号测量与嵌入式调试", "防止过压输入", "active"),
    ("EQ-SE-0006", "数字示波器", "DS1054Z", "LAB-SE-102", "instrument",
     "50MHz 4 通道", "信号测量与嵌入式调试", "防止过压输入", "disabled"),
    ("EQ-SE-0007", "FPGA 开发板", "DE2-115", "LAB-SE-102", "embedded",
     "Cyclone IV EP4CE115", "数字电路与硬件描述语言实验", "注意静电防护", "active"),
    ("EQ-NET-0001", "以太网交换机", "S5735-L24T4S", "LAB-NET-201", "network",
     "24 千兆口 + 4 万兆光口", "网络组网与配置实验", None, "active"),
    ("EQ-NET-0002", "企业路由器", "AR6121", "LAB-NET-201", "network",
     "4 千兆电口", "路由与 NAT 实验", None, "active"),
    ("EQ-NET-0003", "网络协议分析仪", "NetworkXpert-1000", "LAB-NET-201", "network",
     "万兆抓包", "协议分析实验", "校准期间暂停预约", "maintenance"),
    ("EQ-EMB-0001", "STM32 开发板", "STM32F407G-DISC1", "LAB-EMB-301", "embedded",
     "ARM Cortex-M4", "嵌入式系统实验", "注意静电防护", "active"),
    ("EQ-EMB-0002", "逻辑分析仪", "Saleae Logic Pro 8", "LAB-EMB-301", "instrument",
     "8 通道 100MS/s", "数字信号分析", None, "active"),
)

DEMO_ACCOUNTS = (
    ("demoadmin", "演示管理员", ADMIN),
    ("demoteacher", "演示教师", TEACHER),
    ("demostudent", "演示学生", STUDENT),
)


def _time(value: str) -> time:
    return time.fromisoformat(value)


def seed(*, with_accounts: bool = False) -> dict[str, int]:
    """幂等写入演示数据；返回本次新建的记录数。"""
    if with_accounts and DB_MODE != "sqlite":
        raise RuntimeError("禁止在非 SQLite 生产/共享数据库中使用 --with-accounts 创建固定弱口令演示账号。")
    initialize()
    created = {"dept": 0, "labs": 0, "open_hours": 0, "equipment": 0, "accounts": 0}
    with SessionLocal() as db:
        begin_write(db)
        dept = db.scalar(select(Dept).where(Dept.dept_code == DEPT_CODE))
        if dept is None:
            dept = Dept(dept_code=DEPT_CODE, dept_name=DEPT_NAME)
            db.add(dept)
            db.flush()
            created["dept"] = 1
        lab_ids: dict[str, int] = {}
        for spec in LABS:
            lab = db.scalar(select(Lab).where(Lab.lab_code == spec.code))
            if lab is None:
                lab = Lab(lab_code=spec.code, lab_name=spec.name, location=spec.location,
                          time_zone=DEFAULT_TIME_ZONE, is_active=spec.active, dept_id=dept.id)
                db.add(lab)
                db.flush()
                created["labs"] += 1
            lab_ids[spec.code] = lab.id
            existing = {(hour.weekday, hour.opens_at) for hour in db.scalars(
                select(LabOpenHour).where(LabOpenHour.lab_id == lab.id))}
            for weekday, opens_at, closes_at in spec.hours:
                if (weekday, _time(opens_at)) not in existing:
                    db.add(LabOpenHour(lab_id=lab.id, weekday=weekday,
                                       opens_at=_time(opens_at), closes_at=_time(closes_at)))
                    created["open_hours"] += 1
        equipment_codes = set(db.scalars(select(Equipment.equipment_code)))
        for code, name, model, lab_code, category, specs, usage, safety, status in EQUIPMENT:
            if code in equipment_codes:
                continue
            db.add(Equipment(equipment_code=code, equipment_name=name, model=model, lab_id=lab_ids[lab_code],
                             category_code=category, specifications=specs, usage_note=usage,
                             safety_note=safety, status=status))
            created["equipment"] += 1
        db.commit()
    if with_accounts:
        created["accounts"] = _seed_accounts()
    return created


def _seed_accounts() -> int:
    created = 0
    for user_no, name, role in DEMO_ACCOUNTS:
        with SessionLocal() as db:
            exists = user_repo.find_by_number(db, user_no) is not None
        if exists:
            continue
        with SessionLocal() as db:
            create_account(db, NewAccount(user_no=user_no, name=name, college=DEPT_NAME, major="软件工程",
                                          phone="13800000001", password=DEMO_PASSWORD), role)
        created += 1
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="写入智约演示数据（幂等）")
    parser.add_argument("--with-accounts", action="store_true", help="同时创建演示账号（仅限本地开发）")
    args = parser.parse_args()
    created = seed(with_accounts=args.with_accounts)
    print("演示数据已就绪，本次新建：" + ", ".join(f"{key}={value}" for key, value in created.items()))
    if args.with_accounts:
        print("演示账号：demoadmin / demoteacher / demostudent，密码 Demo1234（仅限本地开发）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
