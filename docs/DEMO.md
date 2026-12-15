# Demostración local de recuperación documental

Esta prueba usa cuatro documentos Markdown originales y sintéticos que forman
parte del corpus de ejemplo del repositorio. No son apuntes ni material de
alumnos. El ejecutor llama al importador, al fragmentador, a `LexicalSearch` y a
`prepare_tutor_context` del propio pAImon 2.0.

La prueba no inicia FastAPI, Ollama, PostgreSQL ni modelos y no realiza
solicitudes de red. Comprueba recuperación y preparación de contexto, no la
generación de una respuesta.

## Ejecutar

Desde la raíz del repositorio, con Python 3.14:

```bash
python3.14 docs/run_demo.py
```

Este ejecutor utiliza los módulos de recuperación del proyecto y la biblioteca
estándar de Python; no requiere instalar Ollama, PostgreSQL ni dependencias
adicionales para esta prueba.

Los cuatro archivos están en [`demo-corpus/RA1/`](demo-corpus/RA1/). El prefijo
de directorios permite que el importador asigne el alcance IC10/RA1. Cada archivo
está señalado como material sintético.

## Recorrido

1. El importador lee Markdown local en modo de solo lectura.
2. El fragmentador divide los documentos por sus apartados con los valores
   predeterminados del proyecto.
3. `LexicalSearch` calcula el orden BM25 en memoria.
4. `prepare_tutor_context` selecciona pasajes y asocia referencias a los
   documentos de los que proceden.

La puntuación BM25 sirve para ordenar candidatos dentro de esta consulta. No es
un porcentaje de acierto ni una medida de confianza. Una referencia demuestra
la asociación del pasaje con el documento, no que una futura respuesta sea
correcta.

## Resultado esperado

La ejecución de referencia informa de cuatro documentos, siete fragmentos y
cero advertencias. La consulta recupera tres resultados BM25 y la preparación
del contexto queda en estado `READY`, con cuatro pasajes y referencias a dos
documentos.

Los tres resultados de la ejecución de referencia son:

| Orden | Apartado | Puntuación BM25 |
| --- | --- | ---: |
| 1 | Diferencia al restaurar | 5.337754270659 |
| 2 | Copia incremental | 4.616271810164 |
| 3 | Copia completa | 2.278236632132 |

El contexto preparado tiene `READY`, cuatro pasajes y referencias a «Copias de
seguridad · ejemplo sintético» y «Disponibilidad e integridad · ejemplo
sintético». El ejecutor no genera respuesta. La etiqueta de procedencia
`synthetic://pAImon-2.0/docs/demo-corpus` es local: no es una URL que se consulte.

El resultado corresponde a estos textos sintéticos y a la implementación
incluida. No reproduce la ejecución mostrada en apagani.dev v1.2, que utilizó
otros archivos no incluidos en este repositorio.

El ejecutor informa también del número de documentos y advertencias del
importador. El CLI de búsqueda actual no permite sustituir su
`SOURCE_REPOSITORY` predeterminado; por eso esta demostración llama directamente
a las mismas funciones y asigna al corpus una procedencia sintética explícita.
