from datetime import datetime, timedelta, timezone

from app import models
from app.core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    get_password_hash,
    verify_password,
)
from sqlalchemy.orm import Session


def register_user(
    db: Session, *, email: str, username: str, role: str, full_name: str | None, password: str
) -> models.User:
    user = models.User(
        email=email,
        username=username,
        role=role,
        full_name=full_name,
        hashed_password=get_password_hash(password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, *, identifier: str, password: str) -> models.User | None:
    account = (identifier or "").strip()
    if not account:
        return None

    user = (
        db.query(models.User)
        .filter((models.User.email == account) | (models.User.username == account))
        .first()
    )
    if not user:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


def create_login_token(*, user: models.User) -> str:
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return create_access_token(
        data={"sub": str(user.id), "email": user.email},
        expires_delta=access_token_expires,
    )


USAGE_WRITE_INTERVAL_SECONDS = 60


def utc_now_naive() -> datetime:
    """数据库里已有的时间字段都是 UTC 的 naive datetime，新字段保持一致。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_client_ip(request) -> str:
    """取真实客户端 IP：Nginx 的 X-Real-IP 优先，其次 X-Forwarded-For 最后一项。"""
    headers = getattr(request, "headers", {}) or {}
    ip = (headers.get("x-real-ip") or "").strip()
    if not ip:
        forwarded = headers.get("x-forwarded-for") or ""
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if parts:
            ip = parts[-1]
    if not ip:
        client = getattr(request, "client", None)
        ip = getattr(client, "host", "") or ""
    if ip.startswith("::ffff:"):
        ip = ip[7:]
    return ip[:64] or "unknown"


def record_user_login(db: Session, *, user: models.User, ip: str) -> None:
    """登录成功时写入最近登录时间/IP，同时刷新最近使用时间和 IP。"""
    now = utc_now_naive()
    user.last_login_at = now
    user.last_login_ip = ip
    user.last_used_at = now
    user.last_used_ip = ip
    db.add(user)
    db.commit()


def touch_user_activity(db: Session, *, user: models.User, ip: str) -> None:
    """已登录请求更新最后使用时间/IP；同 IP 60 秒内不重复写库，避免每请求一次提交。"""
    now = utc_now_naive()
    last_used_at = user.last_used_at
    if last_used_at is not None and last_used_at.tzinfo is not None:
        last_used_at = last_used_at.astimezone(timezone.utc).replace(tzinfo=None)
    should_write = (
        last_used_at is None
        or user.last_used_ip != ip
        or (now - last_used_at).total_seconds() >= USAGE_WRITE_INTERVAL_SECONDS
    )
    if not should_write:
        return
    user.last_used_at = now
    user.last_used_ip = ip
    db.add(user)
    db.commit()
