from tempfile import TemporaryDirectory
from pathlib import Path

from sqlalchemy import select

import demo
import init_db
from db import SessionLocal
from models import User


def test_demo_passwords_are_private_and_stable(capsys):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        demo.prepare(home)
        secrets = {name: demo.read_secret(home, name) for name in ("alice", "bob", "database")}
        admin = (home / "bootstrap" / "admin.password").read_text().strip()
        assert len({*secrets.values(), admin}) == 4
        assert capsys.readouterr().out == ""
        demo.prepare(home)
        assert secrets == {name: demo.read_secret(home, name) for name in secrets}
        assert admin == (home / "bootstrap" / "admin.password").read_text().strip()
        demo.show_accounts(home)
        output = capsys.readouterr().out
        assert secrets["alice"] in output and secrets["bob"] in output
        assert secrets["database"] not in output and admin not in output


def test_demo_keeps_accounts_on_restart(api):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        demo.prepare(home)
        init_db.main(lambda name: demo.read_secret(home, name))
        with SessionLocal() as db:
            before = db.scalar(select(User.password_hash).where(User.username == "alice"))
        init_db.main(lambda name: "this-must-not-replace-the-existing-password")
        with SessionLocal() as db:
            after = db.scalar(select(User.password_hash).where(User.username == "alice"))
        assert before == after
        for name in ("alice", "bob"):
            response = api.post("/api/login", json={
                "username": name, "password": demo.read_secret(home, name)
            })
            assert response.status_code == 200
