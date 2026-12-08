"""数据库引擎与会话。

开发期 SQLite：WAL、外键约束，并由 begin 事件显式发出 BEGIN / BEGIN IMMEDIATE；
MySQL：应用内不建表，启动时仅校验 ORM 所需表与列已由 SQL 脚本创建。
"""

from contextvars import ContextVar
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import DB_MODE, DB_URL
from app.core.logging import get_logger

logger = get_logger(__name__)

engine = create_engine(
    DB_URL,
    echo=False,
    future=True,
    pool_pre_ping=DB_MODE == "mysql",
    # MySQL 提升到 READ COMMITTED：预约写路径按固定顺序逐行加锁，避免间隙锁引发死锁。
    isolation_level="READ COMMITTED" if DB_MODE == "mysql" else None,
    connect_args={"check_same_thread": False, "timeout": 8} if DB_MODE == "sqlite" else {},
)

# begin_write() 在会话取得连接之前登记写事务；begin 事件读取并清除标记，使其只作用于紧接着的事务。
_write_txn: ContextVar[bool] = ContextVar("smartlab_write_txn", default=False)

if DB_MODE == "sqlite":

    @event.listens_for(engine, "connect")
    def _configure_sqlite_connection(dbapi_conn, _):  # noqa: ANN001
        # 关闭 pysqlite 的隐式事务，统一由 begin 事件发出 BEGIN / BEGIN IMMEDIATE。
        dbapi_conn.isolation_level = None
        cursor = dbapi_conn.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    @event.listens_for(engine, "begin")
    def _begin_sqlite_transaction(conn) -> None:  # noqa: ANN001
        write = _write_txn.get()
        _write_txn.set(False)
        conn.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def _schema_problems() -> list[str]:
    """ORM 与实际库结构的差异：MySQL 缺表/缺列；SQLite 旧开发库缺列。"""
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    problems: list[str] = []
    for table in Base.metadata.sorted_tables:
        if table.name not in existing:
            if DB_MODE != "sqlite":
                problems.append(f"缺少表 {table.name}")
            continue
        actual = {column["name"] for column in inspector.get_columns(table.name)}
        missing = [column.name for column in table.columns if column.name not in actual]
        if missing:
            problems.append(f"{table.name} 缺少列: {', '.join(missing)}")
    return problems


def initialize_schema() -> None:
    """SQLite 自动创建缺失的表；两种模式都校验结构，不一致时快速失败并提示处理方式。"""
    import app.models  # noqa: F401  导入全部 ORM 模型以完成 metadata 注册

    if DB_MODE == "sqlite":
        database_path = make_url(DB_URL).database
        if database_path and database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        Base.metadata.create_all(engine)
        hint = "请备份并删除该开发库后重新启动以按新结构初始化，或手动执行对应的 ALTER TABLE 语句。"
    else:
        hint = "请先执行 backend/sql/smartlab_schema_mysql80.sql 初始化数据库结构。"
    problems = _schema_problems()
    if problems:
        raise RuntimeError("数据库结构与当前代码不一致 -> " + "; ".join(problems) + " " + hint)
    logger.info("Schema check passed: %d tables (%s).", len(Base.metadata.sorted_tables), DB_MODE)


def begin_write(db: Session) -> None:
    """以写事务开始当前工作单元：SQLite 立即以 BEGIN IMMEDIATE 取得写锁，再读取将被更新的状态。

    必须在会话执行任何语句之前调用；Service 层在每个写工作单元开头调用，并在结束时显式 commit()。
    """
    if DB_MODE != "sqlite":
        return
    if db.in_transaction():
        raise RuntimeError("begin_write() 必须在会话开始事务之前调用")
    _write_txn.set(True)
    try:
        db.connection().exec_driver_sql("SELECT 1")
    finally:
        _write_txn.set(False)


def get_db():
    """FastAPI 依赖：请求级会话，只负责回滚与关闭；写操作由 Service 层显式 commit()。"""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def ping() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("Database ping failed")
        return False
