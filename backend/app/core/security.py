"""PBKDF2, rolling JWT sessions and role dependencies."""

import hashlib
import hmac
import secrets
import time

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.core.config import JWT_ALGORITHM, JWT_EXPIRE_SECONDS, JWT_SECRET, PBKDF2_ITERATIONS, SALT_BYTES
from app.core.database import begin_write, get_db
from app.core.exceptions import ApiError, forbidden, unauthorized
from app.models.entities import AuthSession, User
from app.models.enums import AccountStatus, ReasonCode
from app.repos.user_repo import record_operation

_bearer = HTTPBearer(auto_error=False)
TOKEN_HEADER = "X-SmartLab-Token"
ADMIN = "admin"
TEACHER = "teacher"
STUDENT = "student"
ACCOUNT_DISABLED_MESSAGE = "账号已被禁用，请联系管理员"


def account_disabled() -> ApiError:
    """禁用账号统一返回 403，并在 data 中携带机器可读原因，供客户端据此清理本地会话。"""
    return ApiError(403, ACCOUNT_DISABLED_MESSAGE, {"reason": ReasonCode.ACCOUNT_DISABLED.value})


def hash_password(password: str) -> str:
    salt = secrets.token_hex(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode("ascii"), PBKDF2_ITERATIONS)
    return salt + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    if len(stored) != SALT_BYTES * 2 + 64:
        return False
    salt, expected = stored[:SALT_BYTES * 2], stored[SALT_BYTES * 2:]
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode("ascii"), PBKDF2_ITERATIONS)
    return hmac.compare_digest(digest.hex(), expected)


def create_token(user_id: int, role: str, sid: str, now: int | None = None) -> str:
    now = int(time.time()) if now is None else now
    return jwt.encode(
        {"user_id": user_id, "role": role, "sid": sid, "iat": now, "exp": now + JWT_EXPIRE_SECONDS},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )


def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token, JWT_SECRET, algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "iat", "user_id", "role", "sid"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise unauthorized("登录已过期，请重新登录") from error
    except jwt.InvalidTokenError as error:
        raise unauthorized("无效的登录凭证") from error
    if type(payload["user_id"]) is not int or not isinstance(payload["sid"], str) or len(payload["sid"]) != 43:
        raise unauthorized("无效的登录凭证")
    return payload


def get_current_user(
    request: Request,
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if cred is None:
        raise unauthorized()
    payload = decode_token(cred.credentials)
    now = int(time.time())
    begin_write(db)
    user = db.get(User, payload["user_id"])
    if user is None:
        raise unauthorized("登录已失效，请重新登录")
    if user.status != AccountStatus.ENABLED:
        raise account_disabled()

    # Permission checks use the current account row rather than the role in the JWT.
    update_result = db.execute(
        update(AuthSession)
        .where(
            AuthSession.sid == payload["sid"],
            AuthSession.user_id == user.id,
            AuthSession.last_activity_at > now - JWT_EXPIRE_SECONDS,
        )
        .values(last_activity_at=case(
            (AuthSession.last_activity_at < now, now), else_=AuthSession.last_activity_at,
        ))
    )
    if update_result.rowcount != 1:
        raise unauthorized("登录已失效，请重新登录")
    # 活动时间更新在此显式提交；后续业务的事务由对应 Service 负责。
    db.commit()
    request.state.session_id = payload["sid"]
    request.state.next_token = create_token(user.id, user.role, payload["sid"], now)
    return user


def get_current_user_passive(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """被动鉴权：仅校验令牌、账号与空闲会话，不写活动时间、不续签、不写审计。"""
    if cred is None:
        raise unauthorized()
    payload = decode_token(cred.credentials)
    now = int(time.time())
    user = db.get(User, payload["user_id"])
    if user is None:
        raise unauthorized("登录已失效，请重新登录")
    if user.status != AccountStatus.ENABLED:
        raise account_disabled()
    alive = db.scalar(select(AuthSession.sid).where(
        AuthSession.sid == payload["sid"], AuthSession.user_id == user.id,
        AuthSession.last_activity_at > now - JWT_EXPIRE_SECONDS))
    if alive is None:
        raise unauthorized("登录已失效，请重新登录")
    db.rollback()
    return user


def require_roles(*roles: str):
    def dependency(
        request: Request,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if user.role not in roles:
            begin_write(db)
            record_operation(db, "permission_denied", ",".join(roles), int(time.time()), actor_id=user.id,
                             source_ip=request.client.host if request.client else None)
            db.commit()
            raise forbidden()
        return user

    return dependency


require_admin = require_roles(ADMIN)


def is_frozen(user: User, now: int) -> bool:
    return user.frozen_until is not None and user.frozen_until > now
