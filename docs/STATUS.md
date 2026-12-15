# Estado de pAImon 2.0

pAImon 2.0 es un prototipo académico para explorar la consulta de material
educativo de IC10 — *Seguretat Informàtica*, con alcance inicial en RA1. Este
repositorio no incluye pAImon 3.

## Implementado

- Backend FastAPI con comprobación `/health`, catálogo, ruta interna del tutor y
  demo web opcional.
- Página inicial React/TypeScript/Vite, separada de la interfaz `/demo`.
- Importación local de Markdown, fragmentación determinista, recuperación BM25
  en memoria y preparación de contexto con referencias.
- Adaptador opcional para Ollama, modelos y migraciones de catálogo/cuentas.
- Pruebas sintéticas para recuperación, contexto, API, modelos y componentes de
  persistencia.

## Comprobaciones reproducidas el 15 de diciembre de 2026

- Python 3.14.4 y Node.js 26.13.0; npm 11.20.0.
- Instalación de `backend/requirements-dev.txt` en `backend/.venv/` y
  `pip check`: sin dependencias rotas.
- `pytest -q -rs`: **718 pasadas, 1 omitida**. La prueba omitida requiere
  autorización específica del responsable. Se observó una advertencia de
  deprecación de Starlette/AnyIO.
- `npm ci`: correcto; el informe del lockfile no encontró vulnerabilidades.
- `npm run typecheck` y `npm run build`: correctos.
- `python3.14 docs/run_demo.py`: 4 documentos, 7 fragmentos y 0 advertencias;
  tres resultados BM25 con puntuaciones `5.337754270659`, `4.616271810164` y
  `2.278236632132`; contexto `READY`, cuatro pasajes y referencias a dos
  documentos; no se generó respuesta.
- Uvicorn mínimo en loopback: `/health` respondió HTTP 200 con
  `{"status":"ok"}`. La página React local indicó «Backend disponible».
  Se guardó una captura auténtica en
  [`paimon-frontend-health.png`](paimon-frontend-health.png). La imagen muestra
  únicamente la página inicial y la comprobación de salud.
- Los procesos temporales de Uvicorn y Vite se detuvieron al finalizar la
  captura.

La prueba omitida no se cuenta como superada. El resultado sintético de BM25
comprueba la ejecución del recorrido, no la calidad de la recuperación.

## No validado

- Generación con Ollama y un modelo real.
- Conexión o persistencia en PostgreSQL y aplicación de migraciones sobre una
  base de datos real.
- Respaldo semántico de respuestas, calidad pedagógica o uso con alumnado.
- Despliegue, seguridad de producción o funcionamiento en infraestructura
  compartida.

Las puntuaciones de la demostración corresponden exclusivamente a su corpus
sintético. Las pruebas y la página de estado no sustituyen estas validaciones.
