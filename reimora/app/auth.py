"""Passwort-Login mit Session-Cookie (SQLite), gleitende Gültigkeit, Fehlversuch-Sperre je IP."""
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from . import config

COOKIE = "reimora_session"
_fails: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def gesperrt(ip: str) -> bool:
    with _lock:
        q = _fails[ip]
        grenze = time.monotonic() - config.LOGIN_WINDOW_S
        while q and q[0] < grenze:
            q.popleft()
        return len(q) >= config.LOGIN_MAX_FAILS


def _fehlversuch(ip):
    with _lock:
        _fails[ip].append(time.monotonic())


def reset_limiter():
    with _lock:
        _fails.clear()


def passwort_ok(eingabe: str) -> bool:
    soll = config.access_password()
    if len(soll) < config.MIN_PASSWORD_LEN:
        return False
    return hmac.compare_digest(eingabe.encode(), soll.encode())


def login(conn, passwort: str, ip: str) -> str | None:
    """Gibt das Session-Token zurück oder None (falsches Passwort). Sperre → PermissionError."""
    if gesperrt(ip):
        raise PermissionError("zu viele Fehlversuche")
    if not passwort_ok(passwort or ""):
        _fehlversuch(ip)
        return None
    with _lock:
        _fails.pop(ip, None)
    token = secrets.token_urlsafe(32)
    n = _now()
    conn.execute("DELETE FROM session WHERE laeuft_ab < ?", (_iso(n),))
    conn.execute("INSERT INTO session(token_hash,erstellt,zuletzt,laeuft_ab) VALUES (?,?,?,?)",
                 (_hash(token), _iso(n), _iso(n), _iso(n + timedelta(days=config.SESSION_DAYS))))
    return token


def pruefen(conn, token: str | None) -> bool:
    """Gültig und noch nicht abgelaufen → Gültigkeit gleitend verlängern (höchstens alle 5 min schreiben)."""
    if not token:
        return False
    r = conn.execute("SELECT * FROM session WHERE token_hash=?", (_hash(token),)).fetchone()
    n = _now()
    if not r or r["laeuft_ab"] < _iso(n):
        return False
    if r["zuletzt"] < _iso(n - timedelta(minutes=5)):
        conn.execute("UPDATE session SET zuletzt=?, laeuft_ab=? WHERE token_hash=?",
                     (_iso(n), _iso(n + timedelta(days=config.SESSION_DAYS)), r["token_hash"]))
    return True


def logout(conn, token: str | None):
    if token:
        conn.execute("DELETE FROM session WHERE token_hash=?", (_hash(token),))
