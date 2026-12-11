"""Autenticación y recursos efímeros del tutor; sin sesiones PostgreSQL."""

from dataclasses import replace
import time
from secrets import compare_digest
from threading import Lock
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.content import tutor
from app.content.ollama import OllamaClient, OllamaError
from app.content.search import load_index
from app.core.config import TutorSettings


class TutorBusyError(Exception):
    pass


class ModelNotAllowed(Exception):
    pass


class TutorRuntime:
    def __init__(self, settings: TutorSettings):
        self.settings = settings
        self._index = None
        self._lock = Lock()
        self._client = OllamaClient(settings.ollama)
        self._models_lock = Lock()
        self._models = ()
        self._models_until = 0.0
        self._models_available = False

    def models(self):
        # Un descubrimiento a la vez y caché corta, incluso ante indisponibilidad.
        if time.monotonic() >= self._models_until:
            if self._models_lock.acquire(blocking=False):
                try:
                    try:
                        discovered = self._client.list_models()
                        authorized = self.settings.allowed_models or (self.settings.ollama.model,)
                        self._models = tuple(name for name in discovered if name in authorized)
                        self._models_available = True
                    except OllamaError:
                        self._models, self._models_available = (), False
                    self._models_until = time.monotonic() + 15
                finally:
                    self._models_lock.release()
            else:
                return {"default_model": self.settings.ollama.model, "models": [], "available": False}
        return {"default_model": self.settings.ollama.model, "models": list(self._models),
                "available": self._models_available}

    def ask(self, question, *, course_code, module_code, ra, language, model=None):
        # Una inferencia por proceso; no acumular peticiones costosas en una cola.
        if not self._lock.acquire(blocking=False):
            raise TutorBusyError
        try:
            client = self._client
            if model is not None:
                authorized = self.settings.allowed_models or (self.settings.ollama.model,)
                if model not in authorized:
                    raise ModelNotAllowed
                catalog = self.models()
                if not catalog["available"]:
                    raise OllamaError("UNAVAILABLE")
                if model not in catalog["models"]:
                    raise ModelNotAllowed
                client = OllamaClient(replace(self.settings.ollama, model=model))
            if self._index is None:
                self._index, _ = load_index(self.settings.source_root)
            return tutor.answer_question(self._index, client, question, course_code=course_code,
                                         module_code=module_code, ra=ra, language=language)
        finally:
            self._lock.release()

    def close(self):
        self._index = None


bearer = HTTPBearer(auto_error=False)


def require_tutor(request: Request,
                  credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> TutorRuntime:
    runtime = getattr(request.app.state, "tutor_runtime", None)
    if runtime is None or not runtime.settings.enabled:
        raise HTTPException(404, "No encontrado")
    token = credentials.credentials if credentials is not None else ""
    if (not token or len(token) > 256
            or not compare_digest(token.encode("utf-8"), runtime.settings.token.encode("utf-8"))):
        raise HTTPException(401, "Autenticación requerida", headers={"WWW-Authenticate": "Bearer"})
    return runtime
