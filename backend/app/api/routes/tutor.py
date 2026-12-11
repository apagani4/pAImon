"""Ruta interna síncrona: FastAPI ejecuta el tutor en su pool de hilos."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.tutor_dependencies import ModelNotAllowed, TutorBusyError, TutorRuntime, require_tutor
from app.content.ollama import OllamaError
from app.api.tutor_schemas import TutorAskRequest, TutorAskResponse, TutorCitation

router = APIRouter()


@router.post("/internal/tutor/ask", response_model=TutorAskResponse, include_in_schema=False)
def ask_tutor(body: TutorAskRequest, response: Response,
              runtime: Annotated[TutorRuntime, Depends(require_tutor)]) -> TutorAskResponse:
    try:
        result = runtime.ask(body.question, course_code=body.course_code, module_code=body.module_code,
                             ra=body.ra, language=body.language, **({"model": body.model} if body.model is not None else {}))
    except ModelNotAllowed:
        raise HTTPException(422, "Solicitud de tutor no válida") from None
    except OllamaError:
        raise HTTPException(503, "Lista de modelos no disponible") from None
    except TutorBusyError:
        raise HTTPException(429, "Tutor ocupado; inténtalo más tarde", headers={"Retry-After": "5"}) from None
    except (OSError, ValueError):
        raise HTTPException(503, "Tutor no disponible") from None
    if result.status == "OLLAMA_ERROR":
        response.status_code = (504 if result.error_code == "TIMEOUT" else
                                503 if result.error_code == "UNAVAILABLE" else 502)
    return TutorAskResponse(
        status=result.status, question=result.question, course_code=result.course_code,
        module_code=result.module_code, ra=result.learning_outcome_code, language=result.language,
        model=result.model, text=result.text, error_code=result.error_code,
        warnings=list(result.citation_warnings),
        cited_references=[TutorCitation(citation_id=ref.citation_id, document_id=ref.document_id,
                                       document_title=ref.document_title, relative_path=ref.relative_path,
                                       learning_outcome_code=ref.learning_outcome_code)
                          for ref in result.cited_references],
    )
