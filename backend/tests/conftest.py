import os
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

# db.py 在导入时创建 engine，因此必须先确定测试库。
file = Path(__file__).resolve().parents[1] / ".env.test"
raw = (
    os.getenv("MOVEMATE_TEST_DATABASE_URL")
    or dotenv_values(file).get("MOVEMATE_TEST_DATABASE_URL")
)
if raw:
    url = make_url(raw)
    if url.get_backend_name() != "postgresql" or url.database != "movemate_test":
        raise pytest.UsageError("请指定独立的 PostgreSQL 测试库 movemate_test")
    schema = "mm_" + uuid4().hex
    scoped = url.update_query_dict({"options": "-csearch_path=" + schema})
else:
    temp_db = TemporaryDirectory(prefix="movemate-test-")
    scoped = make_url("sqlite:///" + str(Path(temp_db.name) / "test.db"))

os.environ["DATABASE_URL"] = scoped.render_as_string(hide_password=False)
os.environ["MOVEMATE_TOOL_KEY"] = token_hex(24)
os.environ["HERMES_API_KEY"] = ""
os.environ["MOVEMATE_QUOTE_TIMEOUT_ONCE"] = ""

from accounts import hash_password
from db import Base, SessionLocal, engine
from main import app
from models import User


@pytest.fixture(scope="session")
def api():
    if engine.url != scoped:
        raise RuntimeError("应用已提前加载错误的数据库连接")

    with engine.begin() as conn:
        if raw:
            conn.execute(CreateSchema(schema))
            assert conn.scalar(text("SELECT current_schema()")) == schema
        Base.metadata.create_all(conn)

    try:
        with TestClient(app) as client:
            yield client
    finally:
        if raw:
            with engine.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
        engine.dispose()
        if not raw:
            temp_db.cleanup()


@pytest.fixture(scope="session")
def accounts(api):
    password = "local-pytest-only"
    with SessionLocal.begin() as db:
        users = [
            User(username=name, password_hash=hash_password(password))
            for name in ("a", "b")
        ]
        db.add_all(users)
        db.flush()
        ids = [u.id for u in users]

    result = []
    for uid, name in zip(ids, ("a", "b")):
        response = api.post(
            "/api/login", json={"username": name, "password": password}
        )
        response.raise_for_status()
        token = response.json()["access_token"]
        result.append((uid, {"Authorization": "Bearer " + token}))
    return result
