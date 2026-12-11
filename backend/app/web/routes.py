"""HTTP de demo y puente ASGI autenticado hacia la API J intacta."""

from secrets import compare_digest
from pathlib import Path
import time
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.api.tutor_schemas import TutorAskRequest, TutorAskResponse
from app.web.accounts import AccountConflict, AccountUnavailable, normalize_username
from app.web.language import question_language
from app.web.security import COOKIE, DemoRuntime, LoginLimited, valid_csrf

router = APIRouter(include_in_schema=False)
ASSETS = Path(__file__).parent / "static"


def is_demo_path(path: str) -> bool:
    return path == "/" or path == "/demo" or path.startswith("/demo/")


async def protect_demo(request: Request, call_next):
    if not is_demo_path(request.url.path):
        return await call_next(request)
    runtime = getattr(request.app.state, "demo_runtime", None)
    code, detail = None, None
    if runtime is None or not runtime.settings.enabled:
        code, detail = 404, "No encontrado"
    elif (request.client is None or request.client.host not in {"127.0.0.1", "::1"}
          or request.headers.get("host") != urlsplit(runtime.settings.origin).netloc
          or request.headers.get("sec-fetch-site") == "cross-site"
          or (request.headers.get("origin") is not None and request.headers["origin"] != runtime.settings.origin)):
        code, detail = 403, "Acceso de demo no permitido"
    elif request.method not in {"GET", "HEAD"}:
        if request.headers.get("origin") != runtime.settings.origin:
            code, detail = 403, "Origen no permitido"
        elif request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            code, detail = 415, "Solicitud no válida"
    if (code is None and request.url.path in {"/demo/register", "/demo/account/login"}
            and not runtime.settings.accounts_enabled):
        code, detail = 404, "Registro de cuentas no disponible"
    if code is None and request.url.path in {"/demo/ask", "/demo/logout", "/demo/session", "/demo/profile", "/demo/models"}:
        session = runtime.session(request.cookies.get(COOKIE, ""))
        if session is None:
            code, detail = 401, "Inicia sesión para continuar"
        elif request.method not in {"GET", "HEAD"} and not valid_csrf(request.headers.get("x-csrf-token", ""), session):
            code, detail = 403, "Sesión no válida; vuelve a entrar"
    response = (JSONResponse(status_code=code, content={"detail": detail}) if code is not None
                else await call_next(request))
    response.headers.update({
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    })
    return response


@router.get("/")
def root():
    return RedirectResponse("/demo", status_code=303)


@router.get("/demo")
def page():
    return FileResponse(ASSETS / "index.html")


@router.get("/demo/assets/{name}")
def asset(name: str):
    if name not in {"app.js", "style.css"}:
        raise HTTPException(404, "No encontrado")
    return FileResponse(ASSETS / name)


class DemoLogin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    password: Annotated[str, Field(min_length=16, max_length=256)]


@router.post("/demo/login")
def login(body: DemoLogin, request: Request):
    runtime: DemoRuntime = request.app.state.demo_runtime
    try:
        result = runtime.login(body.password, request.client.host)
    except LoginLimited:
        raise HTTPException(429, "Demasiados intentos; espera un minuto", headers={"Retry-After": "60"}) from None
    if result is None:
        raise HTTPException(401, "Contraseña incorrecta")
    return session_response(request, result)


def session_response(request: Request, result):
    runtime = request.app.state.demo_runtime
    # Rotar y revocar cualquier sesión anterior del mismo navegador.
    runtime.logout(request.cookies.get(COOKIE, ""))
    identifier, session = result
    response = JSONResponse({"authenticated": True, "csrf_token": session.csrf,
                             "expires_in": runtime.settings.session_ttl, "user": identity(session)})
    response.set_cookie(COOKIE, identifier, httponly=True, secure=True, samesite="strict",
                        path="/demo", max_age=runtime.settings.session_ttl)
    return response


@router.get("/demo/session")
def current_session(request: Request):
    session = request.app.state.demo_runtime.session(request.cookies.get(COOKIE, ""))
    if session is None:
        raise HTTPException(401, "Inicia sesión para continuar")
    return {"authenticated": True, "csrf_token": session.csrf,
            "expires_in": max(0, int(session.expires - time.monotonic())), "user": identity(session)}


@router.post("/demo/logout")
def logout(request: Request):
    request.app.state.demo_runtime.logout(request.cookies.get(COOKIE, ""))
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(COOKIE, path="/demo", secure=True, httponly=True, samesite="strict")
    return response


class DemoAskRequest(TutorAskRequest):
    # Compatibilidad con clientes anteriores de demo; la API J sigue exigiendo ca/es.
    language: Literal["ca", "es"] | None = None


@router.post("/demo/ask", response_model=TutorAskResponse)
async def ask(body: DemoAskRequest, request: Request):
    # Comunicación interna sin socket: atraviesa exactamente middleware, auth,
    # validación, dependencia y ruta J, con credencial solo en el servidor.
    token = request.app.state.tutor_runtime.settings.token
    try:
        transport = httpx.ASGITransport(app=request.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            result = await client.post("/internal/tutor/ask", json={**body.model_dump(), "language": body.language or question_language(body.question)},
                                       headers={"Authorization": "Bearer " + token})
        if request.app.state.demo_runtime.session(request.cookies.get(COOKIE, "")) is None:
            raise HTTPException(401, "La sesión ha caducado")
        if result.status_code not in {200, 502, 503, 504}:
            messages = {429: "El tutor está ocupado. Inténtalo en unos segundos.", 422: "Revisa la pregunta y los filtros."}
            raise HTTPException(503 if result.status_code in {401, 404} else result.status_code,
                                messages.get(result.status_code, "El tutor no está disponible"))
        payload = TutorAskResponse.model_validate(result.json())
    except (httpx.HTTPError, ValueError, ValidationError):
        raise HTTPException(503, "El tutor no está disponible") from None
    return JSONResponse(payload.model_dump(), status_code=result.status_code)


class AccountLogin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: Annotated[str, Field(min_length=3, max_length=32)]
    password: Annotated[str, Field(min_length=16, max_length=256)]

    @field_validator("password")
    @classmethod
    def password_characters(cls, value):
        if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("Contraseña incompatible")
        return value

    @field_validator("username")
    @classmethod
    def username_format(cls, value):
        return normalize_username(value)


class AccountRegistration(AccountLogin):
    password_confirmation: Annotated[str, Field(min_length=16, max_length=256)]

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.password_confirmation or not self.password.strip():
            raise ValueError("Revisa la contraseña y su confirmación")
        return self


@router.get("/demo/config")
def public_configuration(request: Request):
    return {"registration_enabled": request.app.state.demo_runtime.settings.accounts_enabled}


def account_runtime(request: Request):
    runtime = request.app.state.demo_runtime
    if not runtime.settings.accounts_enabled:
        raise HTTPException(404, "Registro de cuentas no disponible")
    try:
        runtime.account_attempt(request.client.host)
    except LoginLimited:
        raise HTTPException(429, "Demasiados intentos; espera un minuto", headers={"Retry-After": "60"}) from None
    return runtime


@router.post("/demo/register", status_code=201)
def register(body: AccountRegistration, request: Request):
    runtime = account_runtime(request)
    if not runtime.passwords.slots.acquire(blocking=False):
        raise HTTPException(429, "Servicio ocupado; espera un momento")
    try:
        # No reutilizar el token interno como contraseña de cuenta.
        if compare_digest(body.password.encode(), request.app.state.tutor_runtime.settings.token.encode()):
            raise HTTPException(422, "Elige otra contraseña")
        principal = runtime.account_store.create(body.username, runtime.passwords.hash(body.password))
    except AccountConflict:
        raise HTTPException(409, "No se puede registrar este nombre; elige otro o inicia sesión") from None
    except AccountUnavailable:
        raise HTTPException(503, "Cuentas no disponibles; consulta al operador") from None
    finally:
        runtime.passwords.slots.release()
    # El registro no sustituye ni invalida la sesión activa: iniciar sesión es explícito.
    return {"registered": True, "username": principal.username}


@router.post("/demo/account/login")
def account_login(body: AccountLogin, request: Request):
    runtime = account_runtime(request)
    if not runtime.passwords.slots.acquire(blocking=False):
        raise HTTPException(429, "Servicio ocupado; espera un momento")
    try:
        credentials = runtime.account_store.find(body.username)
        if not runtime.passwords.verify(credentials, body.password):
            raise HTTPException(401, "Usuario o contraseña incorrectos")
        result = runtime.new_session(credentials.principal)
    except AccountUnavailable:
        raise HTTPException(503, "Cuentas no disponibles; consulta al operador") from None
    except LoginLimited:
        raise HTTPException(429, "Servicio ocupado; espera un momento") from None
    finally:
        runtime.passwords.slots.release()
    return session_response(request, result)


def identity(session):
    principal = session.principal
    return ({"id": principal.id, "username": principal.username, "role": principal.role}
            if principal else {"id": None, "username": "Operador de demo", "role": "demo"})


@router.get("/demo/profile")
def profile(request: Request):
    session = request.app.state.demo_runtime.session(request.cookies.get(COOKIE, ""))
    if session is None:
        raise HTTPException(401, "Inicia sesión para continuar")
    return identity(session)


@router.get("/demo/models")
def models(request: Request):
    from app.core.config import APP_VERSION
    return {**request.app.state.tutor_runtime.models(), "version": APP_VERSION}
