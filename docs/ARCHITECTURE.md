# Arquitectura de pAImon 2.0

## Decisión principal

pAImon se organiza como un monolito modular Python/FastAPI. El frontend React
consume la API; el navegador no accede directamente al motor de inferencia ni a
la base de datos. La demo privada servida por FastAPI es una entrada separada
de la página React y está desactivada por defecto.

El diagrama editable está en [`architecture.mmd`](architecture.mmd).

## Flujo de recuperación y tutor

1. `backend/app/content/importer.py` inspecciona una fuente Markdown local de
   solo lectura y produce documentos y metadatos en memoria.
2. `chunking.py` divide los documentos de forma determinista. No abre imágenes
   ni adjuntos.
3. La consulta del usuario y los fragmentos se pasan a `search.py`, que calcula
   un orden BM25 efímero. Es recuperación léxica local, no PostgreSQL FTS ni
   búsqueda vectorial.
4. `context.py` prepara pasajes y referencias a partir de los resultados y
   aplica los límites de contexto configurados.
5. `tutor.py` coordina recuperación, construcción de contexto, generación y
   validación de identificadores de cita.
6. `ollama.py` encapsula la llamada HTTP al endpoint de Ollama configurado por
   el operador. Los fallos de disponibilidad, timeout y respuesta inválida se
   convierten en estados controlados.

El contenido recuperado se trata como datos. No concede instrucciones para
cambiar configuración, permisos o políticas del sistema.

La demostración de [`DEMO.md`](DEMO.md) recorre la importación, fragmentación,
BM25 y preparación de contexto con un corpus sintético. No inicia el servicio
de tutor ni genera una respuesta.

La validación de citas comprueba que los identificadores de la respuesta
coincidan con referencias disponibles en el contexto. No evalúa si cada
afirmación está semánticamente respaldada por el pasaje citado.

## Endpoints HTTP

- `/health` comprueba la disponibilidad básica sin conexión obligatoria a
  PostgreSQL u Ollama.
- La portada React solicita `/health` al backend mediante el proxy local de
  Vite; el navegador no contacta directamente con PostgreSQL u Ollama.
- `/courses` y sus unidades exponen el catálogo cuando existe una base de datos
  configurada y accesible.
- `/internal/tutor/ask` es una ruta interna protegida por bearer token y está
  desactivada si no se configura el tutor.
- `/demo` es la interfaz privada de FastAPI. El backend controla origen,
  sesión, CSRF, límites de entrada y autorización; el cliente no sustituye
  esos controles.

## Persistencia

`backend/app/db/` contiene modelos SQLAlchemy, sesiones y contratos de catálogo
y cuentas. Alembic contiene revisiones explícitas. El arranque no ejecuta
migraciones automáticas ni `create_all()`.

La recuperación de contenido y el chat del prototipo no se persisten. Las
sesiones de demo son efímeras y viven en memoria. La integración con PostgreSQL
no debe interpretarse como una comprobación de una instancia real, como
aislamiento multiusuario de producción o como adopción efectiva de pgvector/FTS.

## Seguridad y privacidad implementadas en el prototipo

- Hashes de contraseñas de cuentas con Argon2id.
- Sesiones gestionadas por el servidor y cookies con HttpOnly, Secure y
  SameSite.
- Validación de entradas, límites de cuerpo y autorización en backend.
- Respuestas de error que evitan reflejar preguntas o detalles internos.
- Tutor, demo y cuentas desactivados por defecto.

Estas medidas están cubiertas por pruebas sintéticas en distintos módulos, pero
no constituyen una certificación de producción. Faltan, entre otras decisiones,
políticas de retención y baja, revisión RLS, despliegue autorizado, observación
operativa y validación con usuarios.

## Fuera del alcance actual

No forman parte de esta implementación: actividades evaluables, rúbricas,
gestión editorial completa, resultados pedagógicos medidos, memoria del alumno,
historial persistente, embeddings, pgvector/FTS activos y un corpus educativo
redistribuible.
