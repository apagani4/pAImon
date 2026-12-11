# Desarrollo

## Estructura

```text
backend/app/api/       Rutas y contratos FastAPI
backend/app/content/   Importación, fragmentación, BM25, contexto y tutor
backend/app/core/      Configuración validada
backend/app/db/        SQLAlchemy, sesiones y contratos de persistencia
backend/app/web/       Demo, sesiones, cuentas y assets estáticos
backend/tests/         Pruebas sintéticas y dobles HTTP/DOM
frontend/src/          Página React inicial
docs/                  Producto, arquitectura, estado y validación
```

## Dependencias

El backend requiere Python `>=3.14,<3.15`. Vite 8 requiere Node.js
`^20.19.0` o `>=22.12.0`; el frontend usa las versiones fijadas en
`package-lock.json`. Instalar dependencias solo en un entorno local autorizado
y no añadir paquetes sin justificar su compatibilidad.

## Flujo de cambios

1. Identificar el módulo y contrato afectados.
2. Mantener el tutor y la persistencia separados de la interfaz.
3. Usar fixtures sintéticas y no incorporar corpus, secretos o datos personales.
4. Ejecutar las comprobaciones aplicables de `docs/VALIDATION.md`.
5. Revisar el diff, los archivos nuevos y la documentación de estado.

Las migraciones son explícitas y no deben ejecutarse automáticamente al arrancar
FastAPI. Las operaciones sobre PostgreSQL, Ollama o una instalación real quedan
fuera del desarrollo local básico.

## Licencia

El código de pAImon se distribuye bajo [Apache License 2.0](../LICENSE). Las
dependencias conservan sus licencias propias; no se incluyen como código
vendorizado ni se relicencian desde este repositorio.
