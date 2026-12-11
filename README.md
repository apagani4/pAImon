# pAImon 2.0

pAImon es un prototipo educativo para apoyar el estudio de **IC10 — Seguretat
Informàtica**. La base técnica combina un backend FastAPI, una interfaz React
inicial y una demo web privada de tutoría. El objetivo del proyecto es explorar
explicaciones contextualizadas y referencias al material autorizado; no es un
producto terminado ni una herramienta de evaluación automática.

## Qué es y qué permite hoy

pAImon prepara contenido Markdown autorizado, lo divide en fragmentos y permite
recuperarlo con BM25 en memoria. El backend también puede construir contexto con
referencias y, cuando el operador lo habilita, enviar ese contexto a Ollama para
generar una respuesta del tutor.

El proyecto está centrado en **IC10 — Seguretat Informàtica**, con foco inicial
en RA1. Incluye integración SQLAlchemy/Alembic y una demo FastAPI con sesiones
efímeras, pero el tutor y la demo están desactivados por defecto.

La portada React y la demo de tutoría son dos entradas distintas:

| Entrada | Código | Qué hace |
| --- | --- | --- |
| Portada | `frontend/src/` | Presenta el proyecto y consulta `/health` mediante el backend |
| Tutoría | `backend/app/` | Sirve la API FastAPI y `/demo` cuando se habilita |

No se incluyen corpus educativos, datos de alumnos, conversaciones, modelos,
credenciales ni configuración de despliegue. La recuperación no usa pgvector ni
PostgreSQL Full Text Search; tampoco hay historial conversacional persistente,
memoria del alumno, actividades evaluables, gestión editorial completa ni
validación pedagógica del MVP.

## Arquitectura

El diagrama fuente está en [`docs/architecture.mmd`](docs/architecture.mmd) y
la explicación técnica en [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

```mermaid
flowchart LR
    browser["Navegador"] --> react["React + Vite<br/>Página inicial"]
    browser --> demo["Demo FastAPI<br/>Desactivada por defecto"]
    demo --> api["API FastAPI"]
    react -->|GET /health| api
    api --> search["Markdown + fragmentación<br/>BM25 en memoria"]
    search --> context["Contexto + citas"]
    context --> ollama["Adaptador Ollama"]
    api --> db["SQLAlchemy/Alembic<br/>PostgreSQL opcional"]
```

El navegador no contacta directamente con Ollama ni con PostgreSQL. La
configuración de la inferencia y del corpus pertenece al proceso backend. La
topología privada de una instalación concreta no forma parte de este checkout.

## Requisitos

- Python `>=3.14,<3.15` para el backend.
- Node.js `^20.19.0` o `>=22.12.0` para Vite 8, y npm compatible.
- PostgreSQL y Ollama solo para activar el catálogo o el tutor; no son
  necesarios para comprobar `/health` ni para ejecutar las pruebas sintéticas
  del backend.

Las versiones y dependencias fijadas están en
[`backend/pyproject.toml`](backend/pyproject.toml),
[`backend/requirements-dev.txt`](backend/requirements-dev.txt) y
[`frontend/package-lock.json`](frontend/package-lock.json).

## Instalación local

Desde la raíz del checkout:

```bash
python3.14 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
```

Para preparar el frontend:

```bash
cd frontend
npm ci
```

Estos comandos instalan únicamente las dependencias declaradas por el proyecto.
No descargan material educativo ni modelos.

## Ejecución de desarrollo

Backend mínimo, sin activar tutor, demo ni base de datos:

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

En otra terminal:

```bash
curl --fail --silent --show-error --include http://127.0.0.1:8765/health
```

La respuesta esperada es HTTP 200 con `{"status":"ok"}`. Este endpoint solo
indica que la aplicación responde; no comprueba PostgreSQL, el corpus ni
Ollama.

Frontend de desarrollo:

```bash
cd frontend
npm run dev
```

La página se sirve en el puerto que indique Vite y usa el proxy local definido
en `frontend/vite.config.ts` para `/health`. `npm run build` ejecuta la
comprobación de tipos y genera `frontend/dist/`.

## Tutor y demo privada

La configuración de ejemplo está en [`backend/.env.example`](backend/.env.example),
pero pAImon no carga archivos `.env` automáticamente. El operador debe exportar
las variables desde el entorno del proceso. Para activar el tutor debe establecer
`PAIMON_TUTOR_ENABLED=true`, generar un token local y usar la fuente autorizada
en `/var/lib/paimon/content/IC10/0226`; la configuración solo acepta un endpoint
Ollama HTTP de loopback con puerto explícito. La demo requiere además
`PAIMON_DEMO_ENABLED=true`, el tutor activado y un hash Argon2id independiente.
El origen de la demo debe ser `http://localhost:<puerto>`.

No se deben habilitar estas opciones con datos personales ni publicar hashes,
tokens o capturas de conversaciones. La configuración de ejemplo documenta los
valores permitidos sin contener secretos.

La demo no es una instancia pública lista para usar. Las sesiones viven en RAM,
las cookies se protegen desde el servidor y la conversación se pierde al cerrar
o recargar la página. Las cuentas mínimas y las migraciones requieren una
revisión operativa independiente.

## Material Markdown autorizado

El checkout no incluye un corpus. Para probar el importador o la recuperación,
prepara fuera del repositorio un directorio con Markdown original o sintético
que tengas permiso para usar. El importador recorre subdirectorios, reconoce un
resultado de aprendizaje cuando el nombre de la carpeta es `RA1`, `RA2`, `RA3`
o `RA4`, y no sigue enlaces simbólicos. No descarga ni abre imágenes o
adjuntos. No copies apuntes privados, datos de alumnos ni material de terceros
al checkout.

Ejemplo seguro con un documento sintético:

```bash
mkdir -p /tmp/paimon-synthetic-content/RA1
cat > /tmp/paimon-synthetic-content/RA1/example.md <<'EOF'
# Control de acceso

Un control de acceso limita qué acciones puede realizar una identidad.
EOF

cd backend
.venv/bin/python -m app.content.check_import \
  --source-root /tmp/paimon-synthetic-content
.venv/bin/python -m app.content.search \
  --source-root /tmp/paimon-synthetic-content \
  --query "control de acceso" --ra RA1 --preview-chars 240
```

Estos comandos preparan y recuperan fragmentos con BM25 en memoria; no llaman
a Ollama ni representan una respuesta generada. Las pruebas del repositorio
usan dobles sintéticos para contratos de generación. La inferencia real solo
se produce si el operador habilita el tutor, proporciona una fuente autorizada
y conecta el backend con una instancia Ollama permitida; esa configuración está
desactivada y no se valida en estas instrucciones.

La validación de citas comprueba que los identificadores emitidos coincidan con
referencias disponibles en el contexto. No demuestra por sí sola que el texto de
la respuesta esté semánticamente respaldado por esas referencias.

## Pruebas y validación

Desde `backend/`:

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
```

Las pruebas usan fixtures sintéticas y dobles para inferencia o HTTP cuando así
se indica. Consulta [`docs/VALIDATION.md`](docs/VALIDATION.md) y
[`docs/STATUS.md`](docs/STATUS.md) para separar código presente, checks
ejecutados y verificaciones operativas pendientes.

## Datos, derechos y licencia

El repositorio no redistribuye los apuntes educativos usados en las pruebas
privadas ni imágenes o adjuntos de esos materiales. El importador lee una fuente
local autorizada en modo de solo lectura y no descarga contenido por sí mismo.

El código de pAImon se distribuye bajo [Apache License 2.0](LICENSE). Las
dependencias conservan sus propias licencias y no se incluyen como código
vendorizado. Una URL de procedencia en el código no concede permiso para
redistribuir su contenido.

## Uso de herramientas de IA

Se han utilizado herramientas de IA como apoyo para programar y redactar parte
de la documentación. El código, los derechos y las decisiones de publicación
requieren revisión humana.

## Documentación

- [Arquitectura](docs/ARCHITECTURE.md)
- [Desarrollo](docs/DEVELOPMENT.md)
- [Producto y límites](docs/PRODUCT.md)
- [Estado](docs/STATUS.md)
- [Validación](docs/VALIDATION.md)
- [Contrato de persistencia](backend/DATABASE.md)
- [Licencia](LICENSE)
