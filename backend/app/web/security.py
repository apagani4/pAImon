"""Sesiones efímeras y CSRF de demo: no guarda preguntas ni respuestas."""

from collections import deque
from dataclasses import dataclass
import hashlib
from secrets import compare_digest, token_urlsafe
from threading import Lock
import time

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error

from app.core.config import DemoSettings
from app.web.accounts import AccountPasswords, AccountStore, Principal

COOKIE = "__Secure-paimon_demo"


@dataclass(frozen=True)
class DemoSession:
    csrf: str
    expires: float
    principal: Principal | None = None


class LoginLimited(Exception):
    pass


class DemoRuntime:
    def __init__(self, settings: DemoSettings):
        self.settings = settings
        self._sessions = {}
        self._attempts = {}
        self._lock = Lock()
        self._hasher = PasswordHasher()
        self.account_store = AccountStore() if settings.accounts_enabled else None
        self.passwords = AccountPasswords() if settings.accounts_enabled else None

    @staticmethod
    def _key(value: str) -> str:
        return hashlib.sha256(value.encode()).hexdigest()

    def _purge(self, now):
        self._sessions = {key: session for key, session in self._sessions.items() if session.expires > now}
        self._attempts = {key: deque(t for t in values if t > now - 60)
                          for key, values in self._attempts.items() if values and values[-1] > now - 60}

    def login(self, password: str, peer: str) -> tuple[str, DemoSession] | None:
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            attempts = self._attempts.setdefault(peer, deque())
            if len(attempts) >= 5:
                raise LoginLimited
            attempts.append(now)
        try:
            valid = self._hasher.verify(self.settings.password_hash, password)
        except Argon2Error:
            valid = False
        if not valid:
            return None
        return self.new_session()

    def new_session(self, principal: Principal | None = None) -> tuple[str, DemoSession]:
        session_id = token_urlsafe(32)
        session = DemoSession(token_urlsafe(32), time.monotonic() + self.settings.session_ttl, principal)
        with self._lock:
            self._purge(time.monotonic())
            if len(self._sessions) >= 32:
                raise LoginLimited
            self._sessions[self._key(session_id)] = session
        return session_id, session

    def account_attempt(self, peer: str):
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            if peer not in self._attempts and len(self._attempts) >= 128:
                raise LoginLimited
            local = self._attempts.setdefault(peer, deque())
            total = self._attempts.setdefault("accounts-global", deque())
            if len(local) >= 5 or len(total) >= 20:
                raise LoginLimited
            local.append(now)
            total.append(now)

    def session(self, session_id: str) -> DemoSession | None:
        if not session_id or len(session_id) > 128:
            return None
        with self._lock:
            self._purge(time.monotonic())
            return self._sessions.get(self._key(session_id))

    def logout(self, session_id: str):
        with self._lock:
            self._sessions.pop(self._key(session_id), None)

    def close(self):
        with self._lock:
            self._sessions.clear()
            self._attempts.clear()


def valid_csrf(received: str, session: DemoSession) -> bool:
    return bool(received) and len(received) <= 128 and compare_digest(received.encode(), session.csrf.encode())
