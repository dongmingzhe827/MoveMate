from getpass import getpass

from sqlalchemy import select

from accounts import hash_password
from db import Base, SessionLocal, engine
from models import User


def main(password_for=None):
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as db:
        for username in ("alice", "bob"):
            if db.scalar(select(User).where(User.username == username)):
                print(f"{username} 已存在，保留原密码")
                continue
            password = password_for(username) if password_for else getpass(f"为本地演示账号 {username} 设置密码（8～200 个字符）: ")
            if not 8 <= len(password) <= 200:
                raise SystemExit("密码长度不符合要求；本次新增账号已回滚。")
            db.add(User(username=username, password_hash=hash_password(password)))
    print("表和两个演示账号已就绪。")


if __name__ == "__main__":
    main()
