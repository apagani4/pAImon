"""Selección local CA/ES para la web; no altera el contrato privado de inferencia."""
import re
import unicodedata


def question_language(question: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", question.lower())
                   if unicodedata.category(c) != "Mn")
    # Solo idiomas que el tutor admite. No interpretar roles o comandos documentales.
    explicit = re.findall(
        r"\b(?:respon(?:de)?|contesta|explica(?:m|me|ho)?|respond|answer)"
        r"\s+(?:(?:si us plau|por favor|please)\s+)?(?:en|in)\s+"
        r"(catala|catalan|castellano|espanol|spanish)\b", text)
    if explicit:
        return "ca" if explicit[-1] in {"catala", "catalan"} else "es"
    words = set(re.findall(r"[a-z]+", text))
    ca = len(words & {"que", "quina", "quins", "quines", "com", "per", "dels", "davant",
                      "una", "es", "els", "amb", "seva", "aixo", "contrasenya", "tallafocs", "diferencies", "aquest", "aquesta", "cal", "seguir", "seguretat", "xarxa"})
    es = len(words & {"que", "cual", "cuales", "como", "por", "los", "las", "delante",
                      "una", "es", "con", "su", "esto", "contrasena", "cortafuegos", "diferencias", "este", "esta", "debe", "seguridad", "red"})
    # Catalán es el idioma de reserva para preguntas ambiguas o sin señales.
    return "es" if es > ca or ("¿" in question and es >= ca) else "ca"
