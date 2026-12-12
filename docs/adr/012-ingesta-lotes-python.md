# ADR 012 — Ingesta BRONZE por lotes parametrizados desde Python

Estado: aceptada.

## Decisión
- Sin almacenamiento externo ni stage: Python lee el CSV en streaming (líneas físicas UTF-8, sin
  encabezado, vacías conservadas, solo se quita el terminador) e inserta lotes de 1000 filas
  parametrizadas, un commit por lote.
- Identidad: `NOM_ARCHIVO = <COD_EJECUCION>/<nombre>`, `NUM_FILA` desde 1. El SHA-256, la semilla y
  el commit se registran en `data/manifiestos/<COD_EJECUCION>.json`.
- Reintento (misma corrida): si la identidad ya tiene filas, se comparan por PK y solo se insertan
  las faltantes; contenido distinto detiene la carga. Nunca se sobrescribe ni se trunca.
- Una corrida FALLIDA no se reabre: se lanza otra corrida (nueva identidad). Las filas parciales de
  la fallida quedan en BRONZE y no se procesan (SILVER filtra por `CLV_EJECUCION`).
- `LOAD DATA LOCAL INFILE` queda como optimización futura, tras probar que preserva cada línea exacta.
