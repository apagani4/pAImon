"""Configuración central: DB fija y tutor privado optativo."""

from dataclasses import dataclass, field
import os
from pathlib import Path
import re

from app.content.ollama import OllamaConfig


APP_TITLE = "pAImon API"
APP_VERSION = "0.1.0"

# Contrato local fijo; no se carga desde .env ni desde el entorno.
DATABASE_DRIVER = "postgresql+psycopg"
DATABASE_CONNECT_ARGS = {
    "host": "/run/postgresql",
    "port": 5432,
    "dbname": "paimon",
    "user": "paimon_api_login",
    "requirepeer": "postgres",
    "require_auth": "none",
    "connect_timeout": 5,
    # /dev/null es un dispositivo, nunca un directorio: fopen falla con ENOTDIR.
    # Evita abrir ~/.pgpass, sin advertencias de permisos ni archivo de secretos.
    "passfile": "/dev/null/paimon-no-password",
}
DATABASE_IDENTITY = (
    "paimon_api_login", "paimon_api_login", "paimon", "pg_catalog, app, pg_temp"
)


# Tutor privado: configuración leída al iniciar FastAPI, nunca abre servicios.
# El corpus no forma parte del repositorio. La ruta es un valor local de
# instalación, no una ruta personal ni una URL que la aplicación descargue.
TUTOR_AUTHORIZED_SOURCE = Path("/var/lib/paimon/content/IC10/0226")


@dataclass(frozen=True)
class TutorSettings:
    enabled: bool = False
    token: str = field(default="", repr=False)
    source_root: Path = TUTOR_AUTHORIZED_SOURCE
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    allowed_models: tuple[str, ...] = ()


def get_tutor_settings() -> TutorSettings:
    enabled = os.environ.get("PAIMON_TUTOR_ENABLED", "false")
    if enabled not in {"true", "false"}:
        raise ValueError("Configuración del tutor privado incompatible")
    if enabled == "false":
        return TutorSettings()
    token = os.environ.get("PAIMON_TUTOR_TOKEN", "")
    # Generar con secrets.token_urlsafe(32); no verifica entropía real del secreto.
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token) or len(set(token)) < 12:
        raise ValueError("Configuración del tutor privado incompatible")
    root = Path(os.environ.get("PAIMON_TUTOR_SOURCE_ROOT", str(TUTOR_AUTHORIZED_SOURCE)))
    if not root.is_absolute() or root != TUTOR_AUTHORIZED_SOURCE:
        raise ValueError("Configuración del tutor privado incompatible")
    try:
        ollama = OllamaConfig(url=os.environ.get("PAIMON_TUTOR_OLLAMA_URL", "http://127.0.0.1:11435"),
                              model=os.environ.get("PAIMON_TUTOR_MODEL", "qwen3.5:9b"),
                              num_predict=int(os.environ.get("PAIMON_TUTOR_NUM_PREDICT", "1024")),
                              timeout=float(os.environ.get("PAIMON_TUTOR_TIMEOUT", "120")),
                              num_ctx=(int(os.environ["PAIMON_TUTOR_NUM_CTX"])
                                       if "PAIMON_TUTOR_NUM_CTX" in os.environ else None))
    except ValueError:
        raise ValueError("Configuración del tutor privado incompatible") from None
    raw_models = os.environ.get("PAIMON_TUTOR_ALLOWED_MODELS", ollama.model).split(",")
    if (not 1 <= len(raw_models) <= 16
            or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", name.strip()) for name in raw_models)):
        raise ValueError("Lista de modelos incompatible")
    return TutorSettings(True, token, root, ollama, tuple(dict.fromkeys(name.strip() for name in raw_models)))


@dataclass(frozen=True)
class DemoSettings:
    enabled: bool = False
    password_hash: str = field(default="", repr=False)
    origin: str = "http://localhost:18765"
    session_ttl: int = 900
    accounts_enabled: bool = False


def get_demo_settings(tutor: TutorSettings) -> DemoSettings:
    enabled = os.environ.get("PAIMON_DEMO_ENABLED", "false")
    if enabled not in {"true", "false"}:
        raise ValueError("Configuración de demo incompatible")
    if enabled == "false":
        return DemoSettings()
    if not tutor.enabled:
        raise ValueError("La demo requiere la API privada habilitada")
    from argon2 import PasswordHasher, Type, extract_parameters
    from argon2.exceptions import Argon2Error
    from urllib.parse import urlsplit
    encoded = os.environ.get("PAIMON_DEMO_PASSWORD_HASH", "")
    origin = os.environ.get("PAIMON_DEMO_ORIGIN", "http://localhost:18765")
    try:
        params = extract_parameters(encoded)
        if (params.type != Type.ID or not 19456 <= params.memory_cost <= 131072
                or not 2 <= params.time_cost <= 5 or not 1 <= params.parallelism <= 4
                or params.hash_len < 32 or params.salt_len < 16):
            raise ValueError
        try:
            if PasswordHasher().verify(encoded, tutor.token):
                raise ValueError  # La contraseña nunca puede ser el token de J.
        except Argon2Error as error:
            from argon2.exceptions import VerifyMismatchError
            if not isinstance(error, VerifyMismatchError):
                raise ValueError from None
        parsed = urlsplit(origin)
        if (parsed.scheme != "http" or parsed.hostname != "localhost" or parsed.port is None
                or origin != f"http://localhost:{parsed.port}" or not 1 <= parsed.port <= 65535):
            raise ValueError
        ttl = int(os.environ.get("PAIMON_DEMO_SESSION_TTL", "900"))
        if not 60 <= ttl <= 3600:
            raise ValueError
    except (ValueError, Argon2Error):
        raise ValueError("Configuración de demo incompatible") from None
    accounts = os.environ.get("PAIMON_DEMO_ACCOUNTS_ENABLED", "false")
    if accounts not in {"true", "false"}:
        raise ValueError("Configuración de cuentas incompatible")
    return DemoSettings(True, encoded, origin, ttl, accounts == "true")
