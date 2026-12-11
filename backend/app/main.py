"""Punto de entrada ASGI del backend."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse

from app.api.routes.catalog import router as catalog_router
from app.api.routes.health import router as health_router
from app.api.routes.tutor import router as tutor_router
from app.api.tutor_dependencies import TutorRuntime, bearer, require_tutor
from app.core.config import APP_TITLE, APP_VERSION, get_demo_settings, get_tutor_settings
from app.db.session import engine
from app.web.routes import is_demo_path, protect_demo, router as demo_router
from app.web.security import DemoRuntime
from app.web.body_limit import AuthBodyLimit


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        settings = get_tutor_settings()
        demo_settings = get_demo_settings(settings)
    except ValueError:
        raise RuntimeError("Configuración del tutor privado incompatible") from None
    previous_runtime = getattr(app.state, "tutor_runtime", None)
    previous_demo = getattr(app.state, "demo_runtime", None)
    demo_runtime = DemoRuntime(demo_settings)
    app.state.demo_runtime = demo_runtime
    runtime = TutorRuntime(settings)
    app.state.tutor_runtime = runtime
    try:
        yield
    finally:
        demo_runtime.close()
        if getattr(app.state, "demo_runtime", None) is demo_runtime:
            if previous_demo is None:
                del app.state.demo_runtime
            else:
                app.state.demo_runtime = previous_demo
        runtime.close()
        if getattr(app.state, "tutor_runtime", None) is runtime:
            if previous_runtime is None:
                del app.state.tutor_runtime
            else:
                app.state.tutor_runtime = previous_runtime
        engine.dispose()


app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)
app.include_router(health_router)
app.include_router(catalog_router)

app.include_router(tutor_router)
app.include_router(demo_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path == "/internal/tutor/ask" or is_demo_path(request.url.path):
        # FastAPI incluye valores de entrada en 422 por defecto: no reflejar preguntas.
        return JSONResponse(status_code=422, content={"detail": "Solicitud de tutor no válida"})
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def protect_private_tutor(request: Request, call_next):
    if request.url.path != "/internal/tutor/ask":
        return await call_next(request)
    # Rechazar antes de leer/validar el cuerpo; ni siquiera un JSON malformado
    # debe activar la ruta deshabilitada o revelar validación sin autenticar.
    try:
        require_tutor(request, await bearer(request))
    except HTTPException as exc:
        response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(AuthBodyLimit)
app.middleware("http")(protect_demo)
