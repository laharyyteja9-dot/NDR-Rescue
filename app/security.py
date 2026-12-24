import base64, hashlib, hmac, time
from cryptography.fernet import Fernet
from .config import settings


def _secret() -> bytes:
    return (settings.app_secret or "dev-only-secret-not-for-production").encode()


def _fernet():
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"tms-key:" + _secret()).digest()))


def encrypt(s: str) -> str:
    return _fernet().encrypt(s.encode()).decode()


def decrypt(s: str) -> str:
    return _fernet().decrypt(s.encode()).decode()


def digest(purpose: str, value: str, n=32) -> str:
    """Keyed one-way hash: lets us compare keys and phones without storing them."""
    return hmac.new(_secret(), f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()[:n]


def make_session(user: str, ttl=12 * 3600) -> str:
    body = f"{user}|{int(time.time()) + ttl}"
    return f"{body}|{digest('session', body, 64)}"


def read_session(cookie: str | None) -> str | None:
    try:
        user, exp, sig = (cookie or "").split("|")
    except ValueError:
        return None
    ok = hmac.compare_digest(sig, digest("session", f"{user}|{exp}", 64))
    return user if ok and int(exp) > time.time() else None
