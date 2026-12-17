# pAImon 2.0

pAImon nació mientras estudiaba SMX. Empecé a probar una idea en IC10 — *Seguretat Informàtica*, RA1: que una herramienta para estudiar pudiera buscar en los materiales de una asignatura y mostrar de dónde obtiene el contexto para ayudar a responder.

## Cómo funciona

El prototipo importa documentos Markdown, los divide en fragmentos y usa búsqueda léxica BM25 para encontrar pasajes relacionados con una consulta. Después prepara esos pasajes con referencias para que un tutor pueda utilizarlos.

## Prueba la demostración

Desde la raíz del repositorio, ejecuta:

```bash
python3.14 docs/run_demo.py
```

La demostración usa cuatro documentos sintéticos y recorre la recuperación y la preparación del contexto. No genera respuestas mediante un modelo. Solo necesita Python 3.14 y la biblioteca estándar: no requiere instalar paquetes, iniciar servicios ni acceder a la red.

Este extracto fiel de una ejecución muestra una consulta y uno de los pasajes recuperados:

```text
Consulta: ¿Qué diferencia hay entre una copia de seguridad completa y una incremental?
Documento: Copias de seguridad · ejemplo sintético
Apartado: Diferencia al restaurar
Puntuación BM25: 5.337754270659
Pasaje: La copia completa repite el conjunto seleccionado. La incremental registra solo
        los cambios desde la ejecución anterior; su recuperación depende de conservar la
        secuencia necesaria.
Contexto: READY; 4 pasajes seleccionados; respuesta generada: false
```

La puntuación ordena resultados de esta consulta y este corpus; no expresa confianza. En [la guía de la demostración](docs/DEMO.md) están el recorrido completo, el corpus y el resultado esperado.

## Estado del proyecto

La recuperación local descrita arriba se puede reproducir. El repositorio también contiene una interfaz experimental de tutor en `/demo`, separada de la página React inicial. Su uso requiere configurar el runtime y habilitar un modelo; la utilidad educativa, la generación real y la operación con servicios externos siguen pendientes de validación.

Este repositorio corresponde a pAImon 2.0. pAImon 3 es una línea posterior con desarrollos distintos; su estado y sus características no se describen aquí. La [ficha de pAImon 2.0 en apagani.dev](https://apagani.dev/projects/paimon/) ofrece contexto adicional. La captura histórica de comprobación de salud se conserva en [`docs/paimon-frontend-health.png`](docs/paimon-frontend-health.png) como referencia técnica.

## Para desarrollar

La demo anterior no requiere dependencias del proyecto. Para desarrollar el backend hacen falta Python 3.14 y las dependencias de desarrollo; para modificar y compilar la página inicial React también hacen falta Node.js y npm:

```bash
python3.14 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
```

Consulta [desarrollo](docs/DEVELOPMENT.md), [arquitectura](docs/ARCHITECTURE.md), [estado](docs/STATUS.md) y [validación](docs/VALIDATION.md) para los procedimientos y su alcance. Ollama y PostgreSQL son integraciones opcionales.

Proyecto de Andrés Pagani. El código se distribuye bajo [Apache License 2.0](LICENSE); las dependencias conservan sus propias licencias.
