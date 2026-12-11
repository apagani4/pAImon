# Producto y límites

## Propósito

pAImon explora un tutor que ayude a comprender y practicar contenidos de
Seguretat Informàtica. El foco educativo inicial es IC10, RA1. La cobertura de
otros resultados de aprendizaje en pruebas técnicas no amplía por sí sola el
MVP ni demuestra aprendizaje.

## Lo que el prototipo ofrece

- Preparación local de Markdown con metadatos y fragmentos.
- Recuperación BM25 en memoria.
- Construcción de contexto con referencias identificables.
- Adaptador opcional para generar una respuesta mediante Ollama.
- Página React mínima para comprobar el backend.
- Demo FastAPI privada con sesión efímera, referencias y selección acotada de
  idioma/modelo cuando el operador la habilita.

## Lo que no demuestra

El código no demuestra calidad pedagógica, mejora del aprendizaje, precisión
general del modelo, seguridad de producción ni disponibilidad operativa. No
incluye actividades evaluables, calificación automática de alto impacto,
historial persistente, memoria personal, aislamiento multiusuario verificado ni
gestión editorial completa.

## Datos y usuarios

El checkout público no contiene apuntes, datos académicos, conversaciones,
imágenes ni modelos. Las pruebas deben usar fixtures sintéticas. Antes de una
prueba con alumnos deben definirse finalidad, minimización, acceso,
conservación, eliminación, consentimiento y responsabilidades de revisión.

## Criterios futuros

Una fase posterior podría evaluar comprensión, aplicación, corrección de errores
y autonomía con instrumentos revisados por docentes. No hay métricas,
resultados ni validación educativa que publicar como si ya existieran.
