import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker

if os.getenv("MOVEMATE_ISOLATED_DEMO") != "1":
    load_dotenv(Path(__file__).with_name(".env"))
demo_url = URL.create("sqlite", database=str(Path(__file__).with_name("movemate.db")))
engine = create_engine(os.getenv("DATABASE_URL") or demo_url, pool_pre_ping=True)

if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        connection.isolation_level = None
        connection.execute("PRAGMA foreign_keys=ON")

    @event.listens_for(engine, "begin")
    def serialize_demo_transactions(connection):
        # SQLite 忽略 FOR UPDATE。单机演示库在读取版本号前就取得写锁，
        # 避免并发确认生成重复待办。多用户部署使用 PostgreSQL 的行锁。
        connection.exec_driver_sql("BEGIN IMMEDIATE")


SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as session:
        yield session
