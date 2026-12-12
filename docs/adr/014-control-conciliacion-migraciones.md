# ADR 014 — Conciliación sin doble conteo y registro de migraciones

Estado: aceptada.
**Modificada por [ADR 015](015-modelo-cinco-tablas-plan-free.md):** el control y el registro de migraciones viven en `CONTROL.CTL_EVENTO`.

## Conciliación
`leídas = rechazadas + ganadoras + duplicadas_descartadas` y
`ganadoras = insertadas + actualizadas + sin_cambio`.
Las líneas vacías son `ESTRUCTURA_INVALIDA` (dentro de rechazadas). `CNT_CONCILIADAS` guarda el
lado derecho de la primera igualdad (no `insertadas + rechazadas` como en el diseño fuente); el
detalle (`duplicadas`, `sin_cambio`) va en `AUD_BITACORA.DES_MENSAJE` y en los artefactos JSON.
Una candidata que pierde frente a una fila ya publicada más reciente cuenta como `sin_cambio`.
Si la conciliación no es exacta, la publicación se bloquea.

## Migraciones
Archivos `sql/migraciones/NNN_*.sql`, idempotentes. `CONTROL.CTL_MIGRACION` registra versión y
SHA-256; si una migración aplicada cambia, el despliegue se detiene. `001_bases.sql` solo con
`--crear-bases` (administrador).
