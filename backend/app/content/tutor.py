"""Recuperación y generación educativa; referencias verificadas solo por ID."""

from dataclasses import dataclass
import re

from app.content.context import SourceReference, build_context
from app.content.ollama import GenerationMetrics, OllamaClient, OllamaError, resolve_passage_aliases
from app.content.search import LexicalSearch


@dataclass(frozen=True)
class TutorResult:
    question: str
    course_code: str
    module_code: str
    learning_outcome_code: str
    language: str
    model: str
    text: str
    available_references: tuple[SourceReference, ...]
    cited_references: tuple[SourceReference, ...]
    citation_warnings: tuple[str, ...]
    status: str
    selected_fragments: int
    chunk_ids: tuple[str, ...]
    context_characters: int
    error_code: str | None = None
    generation_metrics: GenerationMetrics | None = None


def validate_citations(text: str, references: tuple[SourceReference, ...]):
    allowed = {ref.citation_id: ref for ref in references}
    # Incluye IDs acortados o inventados; no los presenta como referencias válidas.
    identifiers = tuple(dict.fromkeys(re.findall(r"\bsrc-[\w-]+", text)))
    cited = tuple(allowed[identifier] for identifier in identifiers if identifier in allowed)
    warnings = tuple("UNKNOWN_CITATION:" + identifier for identifier in identifiers if identifier not in allowed)
    if not cited:
        warnings += ("NO_VALID_CITATIONS",)
    # Etiquetas habituales fuera del contrato [src-...] nunca se validan por número.
    if re.search(r"\[(?!src-)[^\]\n]{1,120}\]", text):
        warnings += ("UNVERIFIED_CITATION_FORMAT",)
    return cited, warnings


def prepare_tutor_context(index: LexicalSearch, question: str, *, course_code: str, module_code: str,
                          ra: str, language: str, max_fragments: int = 5, max_chars: int = 16000,
                          diagnostics: list[dict] | None = None):
    """Único recorrido de recuperación para tutor y comprobador, sin inferencia.

    La traza opcional solo contiene metadatos de los primeros 100 candidatos sin
    cuota. FRAGMENT_LIMIT indica que ya no se evalúan otros filtros para esa fila.
    """
    options = dict(course_code=course_code, module_code=module_code, ra=ra, top_k=100,
                   focused=True, heading_weight=0.5)
    results = index.search(question, max_per_document=3, **options)
    decisions = {}
    def record(result, reason):
        decisions[result.chunk_id] = reason
    context = build_context(question, course_code=course_code, module_code=module_code, ra=ra,
                            language=language, results=results, resolve_chunk=index.get_chunk,
                            max_fragments=max_fragments, max_chars=max_chars,
                            trace=record if diagnostics is not None else None)
    if diagnostics is not None:
        from collections import Counter
        per_document = Counter()
        for position, result in enumerate(index.search(question, max_per_document=0, **options), 1):
            key = (result.source_repository, result.document_id)
            per_document[key] += 1
            reason = ("DOCUMENT_QUOTA" if per_document[key] > 3 else
                      decisions.get(result.chunk_id, "CANDIDATE_LIMIT"))
            diagnostics.append(dict(position=position, chunk_id=result.chunk_id,
                                    document_id=result.document_id, document_title=result.document_title,
                                    relative_path=result.relative_path, heading_path=result.heading_path,
                                    score=result.score, original_score=result.original_score,
                                    expansion_score=result.expansion_score, selected=reason == "SELECTED",
                                    reason=reason))
    return results, context


def answer_question(index: LexicalSearch, client: OllamaClient, question: str, *,
                    course_code: str = "IC10", module_code: str = "0226", ra: str,
                    language: str, max_fragments: int = 5, max_chars: int = 16000) -> TutorResult:
    _, context = prepare_tutor_context(index, question, course_code=course_code, module_code=module_code,
                                       ra=ra, language=language, max_fragments=max_fragments, max_chars=max_chars)
    base = dict(question=question, course_code=course_code, module_code=module_code,
                learning_outcome_code=ra, language=language, model=client.config.model,
                available_references=context.references, selected_fragments=len(context.passages),
                chunk_ids=tuple(p.chunk_id for p in context.passages),
                context_characters=context.character_count)
    if context.status != "READY":
        return TutorResult(**base, text="", cited_references=(), citation_warnings=(), status="NO_CONTEXT")
    try:
        generation = client.chat(context)
    except OllamaError as error:
        return TutorResult(**base, text="", cited_references=(), citation_warnings=(),
                           status="OLLAMA_ERROR", error_code=error.code)
    text, alias_warnings = resolve_passage_aliases(generation.text, context)
    cited, warnings = validate_citations(text, context.references)
    warnings = tuple(dict.fromkeys(alias_warnings + warnings))
    if generation.reached_limit:
        warnings += ("GENERATION_LIMIT_REACHED",)
    if generation.metrics:
        if generation.metrics.finish_reason == "unknown":
            warnings += ("UNEXPECTED_FINISH_REASON",)
        if (generation.metrics.finish_reason != "missing" and not generation.reached_limit
                and len(re.sub(r"\bsrc-[\w-]+", "", generation.text).strip()) < 80):
            warnings += ("SHORT_RESPONSE_REVIEW",)  # Señal, no prueba de truncamiento.
    return TutorResult(**base, generation_metrics=generation.metrics, text=text, cited_references=cited, citation_warnings=warnings,
                       status="GENERATED_WITH_WARNINGS" if warnings else "GENERATED")
