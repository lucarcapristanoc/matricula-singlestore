# ADR 013 — Publicación de GOLD tras validación

Estado: aceptada.
**Modificada por [ADR 015](015-modelo-cinco-tablas-plan-free.md):** se publica una sola tabla (`FACT_MATRICULA`).

## Decisión
1. Cada tabla GOLD se reconstruye completa en `<TABLA>_NVO` (`CREATE TABLE … LIKE`).
2. Se ejecutan las pruebas GOLD sobre las `_NVO` y la conciliación; cualquier FAIL marca la corrida
   FALLIDO y no publica (las `_NVO` quedan para diagnóstico).
3. Si todo pasa, por tabla: `<TABLA>` → `<TABLA>_ANT`, `<TABLA>_NVO` → `<TABLA>`, se borra `_ANT`.

## Consecuencias
- No hay atomicidad entre tablas ni entre bases: mientras la corrida está INICIADA, el dashboard
  muestra "mantenimiento" y tolera errores de consulta.
- Recuperación: si el renombrado se interrumpe, renombrar `_ANT` de vuelta o relanzar la corrida.
- Corridas concurrentes bloqueadas por Dagster (tag limitado a 1) y por `CTL_EJECUCION`.
