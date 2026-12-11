"""Recuperación léxica BM25 local, sin persistencia, inferencia ni red."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path, PurePosixPath
import re
import unicodedata

from app.content.chunking import Chunk, chunk_document
from app.content.importer import ImportResult, classification, import_source

# Palabras funcionales, no sinónimos ni traducción automática.
STOPWORDS = frozenset("a al als amb con de del dels el els en es i la las les lo los o para per por que què un una unes unos uns y és son són com como se s d l".split())


# Andamiaje de preguntas CA/ES, no temas educativos; solo se usa en modo focused.
QUESTION_WORDS = frozenset("quin quina quins quines cual cuales hi ha hay porque perque entre diferencia diferencies diferencias explica explicar important importancia protegir protegirlo configura configurar funciona funcionamiento funcionament compara comparar tenen tiene tienen puc puedo podem".split())


def query_terms(query: str, *, focused: bool = False) -> tuple[str, ...]:
    return tuple(term for term in tokenize(query) if not focused or
                 term not in QUESTION_WORDS)


def tokenize(text: str) -> tuple[str, ...]:
    normalized = "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                         if not unicodedata.combining(char))
    return tuple(word for word in re.findall(r"[^\W_]+", normalized) if word not in STOPWORDS)


# Vocabulario educativo v1: aliases explícitos; sin inferencia ni stemming.
LEXICAL_GROUPS = (
    ("cortafuegos", "cortafocs", "tallafocs", "firewall", "firewalls"),
    ("copia de seguridad", "copias de seguridad", "còpia de seguretat", "còpies de seguretat", "backup", "backups"),
    ("contraseña", "contraseñas", "contrasenya", "contrasenyes", "password", "passwords"),
    ("detección", "detecció"),
    ("almacenamiento", "emmagatzematge"),
    ("intrusión", "intrusiones", "intrusió", "intrusions"),
    ("confidencialidad", "confidencialitat"),
)


def expand_terms(query: str) -> tuple[str, ...]:
    """Expandir solo aliases presentes como secuencias completas de tokens."""
    original = tokenize(query)
    introduced = set()
    for group in LEXICAL_GROUPS:
        aliases = [tokenize(alias) for alias in group]
        if any(any(original[i:i + len(alias)] == alias
                   for i in range(len(original) - len(alias) + 1)) for alias in aliases):
            introduced.update(term for alias in aliases for term in alias)
    return tuple(sorted(introduced - set(original)))


@dataclass(frozen=True)
class SearchResult:
    score: float
    course_code: str
    module_code: str
    learning_outcome_code: str | None
    document_title: str
    relative_path: str
    heading_path: tuple[str, ...]
    chunk_id: str
    document_id: str
    source_repository: str
    source_sha256: str
    requires_teacher_authorized_lab: bool
    matched_terms: tuple[str, ...]
    original_score: float
    expansion_score: float
    expanded_terms: tuple[str, ...]
    preview: str | None = None


class LexicalSearch:
    """Índice efímero de fragmentos permitidos; BM25 k1=1.5, b=0.75."""

    def __init__(self, chunks):
        entries = []
        ids = set()
        for chunk in chunks:
            # Defensa adicional: el importador ya excluye antes de leer.
            if classification(PurePosixPath(chunk.relative_path).name):
                continue
            if chunk.id in ids:
                raise ValueError("Identificador de fragmento duplicado")
            ids.add(chunk.id)
            entries.append((chunk, Counter(tokenize(chunk.text))))
        self._entries = tuple(entries)
        self._chunks_by_id = {chunk.id: chunk for chunk, _ in entries}
        self._heading_terms = {chunk.id: Counter(tokenize(" ".join(chunk.heading_path)))
                               for chunk, _ in entries}

    @property
    def chunk_count(self) -> int:
        return len(self._entries)

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        """Resolver texto canónico permitido, solo en memoria, sin usar previews."""
        return self._chunks_by_id.get(chunk_id)

    def search(self, query: str, *, course_code: str, module_code: str,
               ra: str | None = None, include_module: bool = False,
               top_k: int = 5, preview_chars: int = 0,
               expand: bool = True, max_per_document: int = 0, focused: bool = False,
               heading_weight: float = 0.0) -> tuple[SearchResult, ...]:
        if not math.isfinite(heading_weight) or not 0 <= heading_weight <= 1:
            raise ValueError("Peso de encabezados incompatible")
        if not 1 <= top_k <= 100 or not 0 <= preview_chars <= 500:
            raise ValueError("Requiere top_k 1..100 y preview_chars 0..500")
        if not 0 <= max_per_document <= 100:
            raise ValueError("Requiere max_per_document 0..100 (0 = sin límite)")
        if ra is not None and ra not in {"RA1", "RA2", "RA3", "RA4"}:
            raise ValueError("RA no admitido")
        terms = tuple(sorted(set(query_terms(query, focused=focused))))
        # Reconocer expresiones antes de perder el orden y las repeticiones.
        introduced = expand_terms(query) if expand else ()
        all_terms = terms + introduced
        if not terms:
            return ()
        candidates = [(chunk, frequencies) for chunk, frequencies in self._entries
                      if chunk.course_code == course_code and chunk.module_code == module_code
                      and (ra is None or chunk.learning_outcome_code == ra
                           or (include_module and chunk.learning_outcome_code is None))]
        if heading_weight:
            # Los apartados heredan el tema de sus ancestros aunque no lo repitan.
            candidates = [(chunk, freq + Counter({term: count * heading_weight
                           for term, count in self._heading_terms[chunk.id].items()}))
                          for chunk, freq in candidates]
        if not candidates:
            return ()
        n = len(candidates)
        average = sum(sum(freq.values()) for _, freq in candidates) / n
        if not average:
            return ()
        df = {term: sum(term in freq for _, freq in candidates) for term in all_terms}
        scored = []
        for chunk, freq in candidates:
            matched = tuple(term for term in terms if freq[term])
            expanded_matches = tuple(term for term in introduced if freq[term])
            if not matched and not expanded_matches:
                continue
            if focused and not any(not term.isdecimal() for term in matched + expanded_matches):
                continue  # Números aislados no justifican enviar un pasaje al modelo.
            length = sum(freq.values())
            def bm25(matching):
                return sum((0.15 if focused and term.isdecimal() else 1)
                           * math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                        * freq[term] * 2.5 / (freq[term] + 1.5 * (0.25 + 0.75 * length / average))
                           for term in matching)
            original_score = bm25(matched)
            expansion_score = 0.35 * bm25(expanded_matches)
            score = original_score + expansion_score
            result = SearchResult(
                score, chunk.course_code, chunk.module_code, chunk.learning_outcome_code,
                chunk.document_title, chunk.relative_path, chunk.heading_path, chunk.id,
                chunk.document_id, chunk.source_repository, chunk.source_sha256,
                chunk.requires_teacher_authorized_lab, matched, original_score, expansion_score, expanded_matches,
                chunk.text[:preview_chars] if preview_chars else None,
            )
            scored.append((result, chunk.ordinal))
        scored.sort(key=lambda item: (-item[0].original_score, -item[0].expansion_score, item[0].source_repository,
                                     item[0].relative_path, item[1], item[0].chunk_id))
        selected = []
        per_document = Counter()
        for result, _ in scored:
            key = (result.source_repository, result.document_id)
            if max_per_document and per_document[key] >= max_per_document:
                continue
            selected.append(result)
            per_document[key] += 1
            if len(selected) == top_k:
                break
        return tuple(selected)


def load_index(source_root: Path) -> tuple[LexicalSearch, ImportResult]:
    source = import_source(source_root)
    if any(entry.status == "read_error" for entry in source.inventory) or any(
        warning.code == "directory_unreadable" for warning in source.warnings
    ):
        raise ValueError("Fuente incompleta por errores de lectura")
    return LexicalSearch(chunk for doc in source.documents for chunk in chunk_document(doc)), source


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--query", required=True)
    parser.add_argument("--course", default="IC10")
    parser.add_argument("--module", default="0226")
    parser.add_argument("--ra", choices=("RA1", "RA2", "RA3", "RA4"))
    parser.add_argument("--include-module", action="store_true", help="Incluir introductorios junto al RA")
    parser.add_argument("--top-k", default=5, type=int)
    parser.add_argument("--preview-chars", default=0, type=int, help="Vista previa optativa, máximo 500 caracteres")
    parser.add_argument("--no-expansion", action="store_true", help="BM25 original del Bloque F")
    parser.add_argument("--max-per-document", type=int, default=0,
                        help="Máximo por documento; 0 sin límite (default), 2 permite diversidad")
    args = parser.parse_args(argv)
    if not 1 <= args.top_k <= 100 or not 0 <= args.preview_chars <= 500:
        parser.error("Requiere top-k 1..100 y preview-chars 0..500")
    if not 0 <= args.max_per_document <= 100:
        parser.error("Requiere max-per-document 0..100")
    try:
        index, source = load_index(args.source_root)
        results = index.search(args.query, course_code=args.course, module_code=args.module,
                               ra=args.ra, include_module=args.include_module, top_k=args.top_k,
                               preview_chars=args.preview_chars, expand=not args.no_expansion,
                               max_per_document=args.max_per_document)
    except (OSError, ValueError):
        print("ERROR: fuente no accesible o incompleta; no se realiza la búsqueda")
        return 2
    print(f"Búsqueda léxica BM25 | Fragmentos disponibles: {index.chunk_count} | "
          f"Documentos permitidos: {len(source.documents)} | Advertencias: {len(source.warnings)}")
    for result in results:
        record = asdict(result)
        if result.preview is None:
            del record["preview"]
        print(json.dumps(record, ensure_ascii=False, sort_keys=True))
    print(f"Resultados: {len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
