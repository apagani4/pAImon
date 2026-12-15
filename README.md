# pAImon 2.0

pAImon 2.0 es un prototipo académico que desarrollé durante mi formación en
SMX para explorar cómo consultar material educativo y conservar referencias a
los documentos recuperados. El trabajo se centra en IC10 — *Seguretat
Informàtica*, con un alcance inicial en RA1.

Más información en la [ficha de pAImon 2.0 en apagani.dev](https://apagani.dev/projects/paimon/).

La recuperación de documentos y la generación de respuestas son etapas
separadas. La demostración local de este repositorio recorre la primera con
Markdown sintético.

![Página inicial de pAImon con la comprobación de salud del backend disponible](docs/paimon-frontend-health.png)

*La captura muestra la página inicial React y la respuesta correcta de `/health`; no representa una consulta ni una inferencia.*

## Qué incluye

- Un importador local de documentos Markdown y un fragmentador determinista.
- Recuperación léxica BM25 en memoria, sin embeddings ni base de datos.
- Preparación de contexto con referencias identificables a los fragmentos.
- Backend FastAPI con comprobación de salud, catálogo opcional y rutas de tutor.
- Una página inicial React que consulta `/health`. No es una interfaz de
  consulta al tutor.
- Una demo web separada, servida por FastAPI y desactivada por defecto.
- Un adaptador opcional para Ollama.
- Modelos SQLAlchemy y migraciones Alembic para catálogo y cuentas opcionales.
  La recuperación BM25 y las conversaciones de la demo no se guardan en esa
  base de datos.

## Cómo está organizado

```mermaid
flowchart LR
    docs["Markdown local autorizado o sintético"] --> importer["Importador"]
    importer --> chunks["Fragmentación determinista"]
    query["Consulta del usuario"] --> bm25
    chunks --> bm25["BM25 léxico en memoria"]
    bm25 --> context["Contexto y referencias"]
    context --> tutor["Servicio de tutor FastAPI"]
    tutor -. "opcional" .-> ollama["Adaptador Ollama"]

    browser["Navegador"] --> react["React / Vite\nPágina inicial"]
    react -->|"GET /health"| api["FastAPI"]
    browser -. "demo separada; desactivada por defecto" .-> demo["Interfaz /demo"]
    demo --> tutor

    api --> catalog["Catálogo opcional"]
    api --> tutor
    catalog -. "SQLAlchemy / Alembic" .-> db["PostgreSQL opcional"]

    cli["Herramientas locales"] --> importer
```

El navegador no se conecta directamente con Ollama ni con PostgreSQL. La página
React incluida solo comprueba `/health`; la demo de tutoría es otra interfaz y
requiere activación explícita. El diagrama fuente está en
[`docs/architecture.mmd`](docs/architecture.mmd) y la explicación detallada en
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Tecnologías

Python y FastAPI para el backend; React, TypeScript y Vite para la página
inicial; SQLAlchemy y Alembic para los componentes opcionales de persistencia.
La recuperación y la preparación del contexto se ejecutan en Python y en
memoria.

## Estructura

```text
backend/app/content/   Importación, fragmentación, BM25 y contexto
backend/app/api/       API FastAPI
backend/app/web/       Demo opcional y recursos estáticos
backend/app/db/        Modelos y sesiones opcionales
backend/tests/         Pruebas sintéticas y dobles
frontend/src/          Página inicial React
docs/                  Arquitectura, estado, desarrollo y demostración
```

## Requisitos e instalación

- Python `>=3.14,<3.15` para el backend.
- Node.js `^20.19.0` o `>=22.12.0` y npm para el frontend.
- Ollama y PostgreSQL solo si se va a probar la integración opcional que los
  necesita. No hacen falta para la búsqueda BM25 ni para la demo sintética.

Desde la raíz del repositorio:

```bash
python3.14 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd frontend && npm ci
```

Estas instrucciones preparan dependencias; no descargan corpus educativos ni
modelos.

## Ejecución local

En una terminal, inicia el backend mínimo en loopback:

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

En otra terminal, inicia la página React:

```bash
cd frontend
npm run dev
```

Vite muestra la dirección local en la consola y envía `/health` al backend por
el proxy de desarrollo. Si FastAPI no está iniciado, la página puede seguir
cargándose, pero indicará que el backend no responde. La ruta de salud solo
comprueba que la aplicación responde; no valida el catálogo, el corpus ni
Ollama.

Para comprobar la compilación del frontend:

```bash
cd frontend
npm run typecheck
npm run build
```

## Recuperación documental reproducible

El repositorio no incluye el corpus usado en la demostración de apagani.dev.
Incluye un corpus **sintético distinto** y un ejecutor que llama al importador,
fragmentador, búsqueda BM25 y preparación de contexto existentes. No inicia
FastAPI, Ollama, PostgreSQL ni modelos.

Con Python 3.14, desde la raíz:

```bash
python3.14 docs/run_demo.py
```

La consulta recupera fragmentos relacionados con copias de seguridad y prepara
un contexto con referencias. Las puntuaciones dependen de este corpus concreto;
no son porcentajes de confianza ni una evaluación de calidad de recuperación.
Los documentos y el resultado esperado se describen en
[`docs/DEMO.md`](docs/DEMO.md). La demostración web de apagani.dev corresponde a
otra ejecución registrada y no debe confundirse con estos resultados.

## Pruebas

Desde `backend/`:

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
```

Las pruebas usan fixtures sintéticas y dobles para algunas interfaces externas.
Su resultado no valida una instancia real de PostgreSQL, una inferencia de
Ollama, la seguridad de producción ni la utilidad educativa. Consulta
[`docs/VALIDATION.md`](docs/VALIDATION.md) y
[`docs/STATUS.md`](docs/STATUS.md) para el alcance y las últimas comprobaciones
registradas.

## Alcance y límites

El tutor y la demo web están desactivados por defecto. La generación con un
modelo real, la persistencia PostgreSQL y la utilidad pedagógica con alumnos no
se han validado. La comprobación de referencias no determina si una respuesta
está respaldada semánticamente por los pasajes citados. El prototipo no incluye
historial conversacional persistente, memoria del alumno ni resultados
educativos medidos. pAImon 3 corresponde a desarrollos posteriores y no forma
parte de este repositorio.

## Autoría y licencia

Proyecto de Andrés Pagani. El código de este repositorio se distribuye bajo
[Apache License 2.0](LICENSE). Las dependencias mantienen sus propias
licencias. El repositorio no incluye apuntes educativos ni datos de alumnos.
