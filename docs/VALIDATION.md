# Validación local

Las comprobaciones de esta guía son locales y deben ejecutarse con datos
sintéticos. No arrancan PostgreSQL, Ollama, túneles, contenedores ni servicios
compartidos.

## Backend

Desde `backend/`, con el entorno ya preparado:

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
```

La suite contiene pruebas unitarias, contratos FastAPI con dobles, comprobación
de seguridad de la demo, modelos y migraciones sin aplicar DDL real. El éxito de
esta suite no verifica una base PostgreSQL ni una inferencia real.

## Frontend

Desde `frontend/`:

```bash
npm run typecheck
npm run build
```

El build escribe `frontend/dist/`, que está excluido por `.gitignore`. No es un
despliegue y no prueba la experiencia visual completa.

## Documentación y seguridad

Antes de compartir una versión:

```bash
git diff --check
git status --short --ignored
```

Revisar también el historial con herramientas de solo lectura y buscar rutas
personales, secretos, logs, bases de datos, certificados, corpus y material de
terceros. No imprimir los valores encontrados. Un secreto que haya aparecido en
Git requiere revocación o rotación aunque luego se borre del árbol.

## Límites

No se deben ejecutar migraciones automáticas, conectar con bases reales, leer
fuentes educativas no autorizadas, descargar imágenes, arrancar modelos pesados
ni publicar el remoto como parte de esta validación.
