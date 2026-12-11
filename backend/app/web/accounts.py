"""Persistencia y hashing de cuentas; sin conexión durante importación."""
from dataclasses import dataclass
import re
from threading import BoundedSemaphore
import uuid

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import Argon2Error
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db.accounts import UserAccount
from app.db.connection_security import DatabaseConfigurationError


@dataclass(frozen=True)
class Principal:
    id: str
    username: str
    role: str = "student"


@dataclass(frozen=True)
class Credentials:
    principal: Principal
    password_hash: str


class AccountUnavailable(Exception):
    pass


class AccountConflict(Exception):
    pass


def normalize_username(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9_][a-z0-9_-]{2,31}", value):
        raise ValueError("Usa de 3 a 32 letras, números, guiones o guiones bajos")
    return value


class AccountStore:
    def __init__(self):
        from app.db.session import SessionFactory
        self.factory = SessionFactory

    def find(self, username: str) -> Credentials | None:
        try:
            with self.factory() as session, session.begin():
                row = session.scalar(select(UserAccount).where(UserAccount.username == username))
                return None if row is None else Credentials(
                    Principal(str(row.id), row.username, row.role), row.password_hash)
        except (SQLAlchemyError, DatabaseConfigurationError):
            raise AccountUnavailable from None

    def create(self, username: str, password_hash: str) -> Principal:
        principal = Principal(str(uuid.uuid4()), username)
        try:
            with self.factory() as session, session.begin():
                session.add(UserAccount(id=uuid.UUID(principal.id), username=username,
                                        password_hash=password_hash, role="student"))
        except IntegrityError:
            raise AccountConflict from None
        except (SQLAlchemyError, DatabaseConfigurationError):
            raise AccountUnavailable from None
        return principal


class AccountPasswords:
    def __init__(self):
        self.hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
        self.dummy = self.hasher.hash(uuid.uuid4().hex)
        self.slots = BoundedSemaphore(2)

    def hash(self, password: str) -> str:
        return self.hasher.hash(password)

    def verify(self, credentials: Credentials | None, password: str) -> bool:
        encoded = credentials.password_hash if credentials else self.dummy
        try:
            params = extract_parameters(encoded)
            if (params.type != Type.ID or not 19456 <= params.memory_cost <= 131072
                    or not 2 <= params.time_cost <= 5 or not 1 <= params.parallelism <= 4
                    or params.hash_len < 32 or params.salt_len < 16):
                raise AccountUnavailable
            valid = self.hasher.verify(encoded, password)
            return valid and credentials is not None and credentials.principal.role == "student"
        except Argon2Error:
            return False
