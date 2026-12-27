"""Admin authentication (signed session cookie) and phone normalization."""
import hmac
import re

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, URLSafeSerializer

from .config import settings

_serializer = URLSafeSerializer(settings.secret_key, salt="admin-session")
COOKIE_NAME = "rtf_admin"
MEMBER_COOKIE = "rtf_member"
_member_serializer = URLSafeSerializer(settings.secret_key, salt="member-record")


def check_credentials(username: str, password: str) -> bool:
    ok_user = hmac.compare_digest(username, settings.admin_username)
    ok_pass = hmac.compare_digest(password, settings.admin_password)
    return ok_user and ok_pass


def make_session_token() -> str:
    return _serializer.dumps({"admin": True})


def is_admin(request: Request) -> bool:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return False
    try:
        return bool(_serializer.loads(token).get("admin"))
    except BadSignature:
        return False


def require_admin(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})


def normalize_phone(raw: str) -> str | None:
    """Return +1XXXXXXXXXX for US numbers, or None if it doesn't look valid."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return None


def check_member_code(code: str) -> bool:
    expected = settings.member_record_code
    return bool(expected) and hmac.compare_digest(code.strip(), expected)


def make_member_token() -> str:
    return _member_serializer.dumps({"member": True})


def is_member(request: Request) -> bool:
    """True for a logged-in leader or a member who entered the shared recording code."""
    if not settings.member_record_code:
        return False
    token = request.cookies.get(MEMBER_COOKIE)
    if not token:
        return False
    try:
        return bool(_member_serializer.loads(token).get("member"))
    except BadSignature:
        return False


_attempts: dict[str, list[float]] = {}


def allow(key: str, limit: int, per_seconds: int) -> bool:
    """Tiny in-memory rate limiter (per process). Returns False once `limit` calls happen in the window."""
    import time

    now = time.time()
    recent = [t for t in _attempts.get(key, []) if now - t < per_seconds]
    if len(recent) >= limit:
        _attempts[key] = recent
        return False
    recent.append(now)
    _attempts[key] = recent
    return True
