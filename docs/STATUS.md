# Estado actual

pAImon 2.0 es un prototipo técnico para estudiar IC10 — Seguretat Informàtica.
El backend, la portada React y la demo privada de tutoría están incluidos en
este repositorio. La demo y el tutor permanecen desactivados por defecto.

## Implementado

- Backend FastAPI con `/health`, catálogo, tutor interno y `/demo` opcional.
- Portada React/TypeScript/Vite que consulta `/health`.
- Importación local de Markdown, fragmentación determinista y exclusiones de
  fuente.
- Recuperación BM25 efímera, construcción de contexto, referencias y validación
  de identificadores de cita.
- Adaptador Ollama opcional con límites y estados de error controlados.
- Integración SQLAlchemy/Psycopg y Alembic con migraciones explícitas.
- Argon2id, sesiones en memoria, cookies protegidas, CSRF y autorización en la
  demo.

## Comprobado localmente

- `pip check`: sin dependencias rotas.
- `pytest -q`: **718 pasadas y 1 omitida** en Python 3.14.4 con las versiones
  fijadas. La omitida es `test_only_target_sheet_has_new_schema_and_remains_pending`,
  una comprobación interna que exige una variable de autorización explícita y
  un archivo de evidencias que no forma parte de este repositorio.
- `npm run typecheck` y `npm run build`: correctos con las dependencias del
  `package-lock.json`.
- En una ejecución local aislada, Uvicorn respondió `/health` con HTTP 200 y
  Vite sirvió la portada con HTTP 200 en loopback.
- El importador y la búsqueda BM25 procesaron un Markdown sintético sin llamar
  a Ollama.
- Los enlaces documentales y `git diff --check`: correctos.

Las pruebas emitieron una advertencia de deprecación de Starlette y advertencias
de limpieza de fixtures temporales. No alteraron el resultado. Estas
comprobaciones no validan una instalación de producción.

## No cubierto

- Conexión a PostgreSQL, permisos reales o aplicación de migraciones.
- Acceso a corpus educativo real, derechos de redistribución o uso con alumnos.
- Conectividad a Ollama, generación real y retención de datos.
- Despliegue, red privada, túneles, contenedores o servicios externos.
- Calidad pedagógica, resultados de aprendizaje o seguridad de producción.
- Revisión visual de la demo habilitada con contenido sintético.

La recuperación actual no usa pgvector ni PostgreSQL Full Text Search. Tampoco
hay actividades evaluables, memoria del alumno ni historial conversacional
persistentemente almacenado.
