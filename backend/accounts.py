import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from models import LoginToken, User

router = APIRouter()
bearer = HTTPBearer(auto_error=False)
ITERATIONS = 600_000


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = secrets.token_bytes(16) if salt is None else salt
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"{salt.hex()}:{digest.hex()}"


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: SecretStr = Field(min_length=1, max_length=200)


@router.post("/api/login")
def login(body: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None:
        raise HTTPException(401, "账号或密码不正确")
    salt = bytes.fromhex(user.password_hash.split(":", 1)[0])
    actual = hash_password(body.password.get_secret_value(), salt)
    if not hmac.compare_digest(actual, user.password_hash):
        raise HTTPException(401, "账号或密码不正确")
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    db.add(LoginToken(digest=digest, user_id=user.id,
                      expires_at=datetime.now(timezone.utc) + timedelta(hours=8)))
    db.commit()
    return {"access_token": token, "token_type": "bearer"}


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    if credentials is None:
        raise HTTPException(401, "请先登录")
    digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    user = db.scalar(select(User).join(LoginToken).where(
        LoginToken.digest == digest, LoginToken.expires_at > datetime.now(timezone.utc)))
    if user is None:
        raise HTTPException(401, "登录已失效")
    return user
