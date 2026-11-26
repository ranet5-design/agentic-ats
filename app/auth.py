"""Authentication: PBKDF2-SHA256 password hashes and HMAC-SHA256 signed bearer tokens (JWT HS256 format).

Roles:  recruiter       - upload resumes, create jobs, run rankings, REQUEST decisions
        hiring_manager  - everything a recruiter can do + APPROVE/DENY consequential decisions
        admin           - user management, retention purge, index rebuild, audit verification
"""
import base64
import hashlib
import hmac
import json
import os
import time

from . import db
from .config import SECRET_KEY, TOKEN_TTL_SECONDS

ROLES = ("recruiter", "hiring_manager", "admin")


def hash_password(pw: str, salt: bytes | None = None, iterations: int = 200_000) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, it, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(dk.hex(), h)
    except Exception:
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue_token(user: dict) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    now = int(time.time())
    payload = _b64(json.dumps({"sub": user["id"], "email": user["email"], "role": user["role"],
                               "iat": now, "exp": now + TOKEN_TTL_SECONDS}).encode())
    sig = _b64(hmac.new(SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def verify_token(token: str):
    try:
        header, payload, sig = token.split(".")
        good = _b64(hmac.new(SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(good, sig):
            return None
        data = json.loads(_unb64(payload))
        if data["exp"] < time.time():
            return None
        user = db.q("SELECT id,email,name,role FROM users WHERE id=?", (data["sub"],), one=True)
        return user
    except Exception:
        return None


def sign_decision(user: dict, payload: dict) -> str:
    """Approval signature: binds approver identity to the exact decision content."""
    body = json.dumps({"approver": user["email"], **payload}, sort_keys=True, default=str)
    return hmac.new(SECRET_KEY.encode(), body.encode(), hashlib.sha256).hexdigest()


def create_user(email, name, role, password):
    assert role in ROLES
    return db.x("INSERT OR IGNORE INTO users(email,name,role,pw_hash,created_at) VALUES(?,?,?,?,?)",
                (email.lower(), name, role, hash_password(password), db.now()))


def authenticate(email, password):
    u = db.q("SELECT * FROM users WHERE email=?", (email.lower(),), one=True)
    if u and check_password(password, u["pw_hash"]):
        return {k: u[k] for k in ("id", "email", "name", "role")}
    return None
