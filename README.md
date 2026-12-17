# pAImon 2.0

Empecé pAImon durante mi formación en SMX porque quería explorar una pregunta concreta: ¿puede un asistente ayudar a estudiar a partir de los materiales de una asignatura y mostrar de qué documentos obtiene el contexto?

El primer terreno de prueba es IC10 — *Seguretat Informàtica*, RA1. pAImon importa documentos Markdown, los divide en fragmentos y usa búsqueda léxica BM25 para seleccionar pasajes relacionados con una consulta. Después prepara esos pasajes con referencias para que un tutor pueda trabajar con ellos.

## Pruébalo ahora

La experiencia reproducible incluida hoy es una demostración de recuperación documental con cuatro textos sintéticos. No genera una respuesta de tutor ni ejecuta un modelo:

```bash
python3.14 docs/run_demo.py
```

El comando usa solo la biblioteca estándar de Python y el código de recuperación del proyecto. No necesita instalar paquetes, iniciar un servidor, descargar materiales educativos, conectar con Ollama o PostgreSQL, ni acceder a la red. Imprime la consulta, los pasajes recuperados, sus puntuaciones BM25 y las referencias preparadas. Las puntuaciones ordenan resultados de este corpus; no son porcentajes de confianza.

Consulta [cómo funciona la demo](docs/DEMO.md) para ver el recorrido, el corpus y el resultado esperado.

## Qué intenta resolver

Cuando alguien pregunta por un concepto de clase, una respuesta útil debería poder relacionarse con el material de estudio pertinente. pAImon explora ese recorrido: localizar pasajes, conservar su procedencia y ofrecerlos como contexto a un tutor. Por ejemplo, ante «¿Qué diferencia hay entre una copia completa y una incremental?», la demo encuentra apartados sintéticos sobre ambas copias y prepara referencias a los documentos de origen.

Esto demuestra búsqueda y preparación de contexto, no que un tutor haya contestado ni que la explicación sea pedagógicamente correcta.

## Qué puedes probar y qué está en desarrollo

- **Disponible localmente:** importación de Markdown sintético, fragmentación, recuperación BM25 y preparación de contexto con referencias, mediante el comando anterior.
- **Existe como interfaz experimental:** una demo web de tutor en `/demo`, separada de la página React inicial. Usa un runtime de demo y requiere configuración explícita. La respuesta depende de un modelo habilitado; no es una demo sintética de inferencia ni está lista como prueba autónoma para visitantes.
- **En desarrollo o pendiente de validación:** utilidad del tutor con estudiantes, generación real, persistencia y operación con servicios externos. La presencia de código o pruebas no acredita su funcionamiento publicado.

La imagen histórica de comprobación de salud se conserva en [`docs/paimon-frontend-health.png`](docs/paimon-frontend-health.png) como referencia técnica; no representa la experiencia educativa.

## pAImon 2.0 y pAImon 3

Este repositorio documenta pAImon 2.0 y su prototipo. pAImon 3 es una línea posterior con desarrollos distintos; sus características y estado no se atribuyen a este proyecto. La ficha de [pAImon 2.0 en apagani.dev](https://apagani.dev/projects/paimon/) ofrece contexto adicional.

## Si quieres desarrollar el prototipo

Para trabajar en el backend hacen falta Python 3.14 y las dependencias de desarrollo. Para modificar y compilar la página inicial React se necesitan además Node.js y npm. La demo de recuperación anterior no requiere esas instalaciones.

```bash
python3.14 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
```

Consulta [desarrollo](docs/DEVELOPMENT.md) para los comandos de backend, frontend y pruebas; [estado](docs/STATUS.md) y [validación](docs/VALIDATION.md) para distinguir evidencia local de capacidades operativas. Ollama y PostgreSQL son integraciones opcionales, no requisitos para probar la recuperación sintética.

Proyecto de Andrés Pagani. El código se distribuye bajo [Apache License 2.0](LICENSE); las dependencias conservan sus propias licencias.
