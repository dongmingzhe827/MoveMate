"""Bootstrap MoveMate's dedicated demo database. No passwords in Docker logs."""

import os
from pathlib import Path
import secrets
import sys


def prepare(home: Path, *, container=False):
    # Docker services read the files as different non-root UIDs. Only the two
    # named volumes are shared, and consumers mount them read-only.
    mode = 0o444 if container else 0o600
    login, bootstrap = home / "credentials", home / "bootstrap"
    for folder in (login, bootstrap):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if container:
            folder.chmod(0o755)

    def write_once(path, content):
        if not path.exists():
            with path.open("x", encoding="ascii") as stream:
                stream.write(content + "\n")
            path.chmod(mode)

    for name in ("alice", "bob", "database"):
        write_once(login / name, secrets.token_hex(20))
    write_once(bootstrap / "admin.password", secrets.token_hex(32))
    password = (login / "database").read_text(encoding="ascii").strip()
    if len(password) != 40 or not all(ch in "0123456789abcdef" for ch in password):
        raise SystemExit("演示库密码文件损坏，已停止初始化。")
    # psql's \gexec runs each CREATE outside a transaction, once per cluster.
    write_once(bootstrap / "01-movemate.sql", rf"""SELECT 'CREATE ROLE movemate LOGIN PASSWORD ''{password}'''
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='movemate')
\gexec
SELECT 'CREATE DATABASE movemate OWNER movemate'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='movemate')
\gexec""")


def read_secret(home, name):
    path = home / "credentials" / name
    if not path.is_file():
        raise SystemExit("请先启动演示环境。")
    return path.read_text(encoding="ascii").strip()


def show_accounts(home):
    for name in ("alice", "bob"):
        print(name, read_secret(home, name))


def start(home, check_only=False):
    from sqlalchemy.engine import URL

    local = "MOVEMATE_DEMO_PORT" in os.environ
    url = URL.create(
        "postgresql+psycopg", username="movemate",
        password=read_secret(home, "database"), database="movemate",
        host="127.0.0.1" if local else "db",
        port=int(os.environ.get("MOVEMATE_DEMO_PORT", "5432")),
    )
    # Set the connection before importing db.py. Ignore any unrelated .env
    # credentials, including paid model keys, in the isolated demo.
    os.environ.update(DATABASE_URL=url.render_as_string(hide_password=False),
                      HERMES_API_KEY="", MOVEMATE_TOOL_KEY="", MOVEMATE_ISOLATED_DEMO="1",
                      MOVEMATE_QUOTE_TIMEOUT_ONCE="")
    import init_db

    init_db.main(lambda name: read_secret(home, name))
    if check_only:
        from sqlalchemy import text
        with init_db.engine.connect() as conn:
            row = conn.execute(text(
                "SELECT current_database(), current_user, "
                "current_setting('is_superuser'), count(*) FROM users"
            )).one()
        if row[:3] != ("movemate", "movemate", "off") or row[3] < 2:
            raise SystemExit("演示库检查失败。")
        print("PostgreSQL OK (database=movemate, user=movemate, superuser=off)")
        return

    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1" if local else "0.0.0.0", port=18080)


if __name__ == "__main__":
    home = Path(os.environ.get("MOVEMATE_DEMO_HOME", "/run/movemate"))
    action = sys.argv[1] if len(sys.argv) == 2 else ""
    if action == "prepare":
        prepare(home, container=True)
    elif action == "credentials":
        show_accounts(home)
    elif action in {"serve", "check"}:
        start(home, check_only=(action == "check"))
    else:
        raise SystemExit("python demo.py {prepare|serve|check|credentials}")
