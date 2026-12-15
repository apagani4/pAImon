---
title: Copias de seguridad · ejemplo sintético
---

# Copias de seguridad

Material original y sintético para probar la búsqueda local de pAImon 2.0. No
procede de apuntes ni de una fuente educativa externa.

## Copia completa

Una copia completa guarda todos los datos seleccionados cada vez que se ejecuta.
Restaurar el conjunto resulta directo, pero cada ejecución puede necesitar más
tiempo y espacio.

## Copia incremental

Una copia incremental guarda los cambios desde la copia más reciente, tanto si
fue completa como incremental. Para restaurar, se necesita la copia completa y
aplicar después las incrementales en orden.

## Diferencia al restaurar

La copia completa repite el conjunto seleccionado. La incremental registra solo
los cambios desde la ejecución anterior; su recuperación depende de conservar la
secuencia necesaria.
