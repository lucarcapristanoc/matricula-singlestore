# ADR 006 — Modelo estrella en GOLD

Estado: aceptada (diseño heredado del proyecto fuente, adaptado a Helios).
**Modificada por [ADR 015](015-modelo-cinco-tablas-plan-free.md):** en el plan Free GOLD es un único hecho ancho; la estrella se conserva para un workspace dedicado.

## Contexto
Los reportes miden matrículas, retiros, promedio e ingresos por carrera, semestre y día.

## Decisión
- Un hecho `FACT_MATRICULA` (grano: una matrícula; `COD_MATRICULA` como dimensión degenerada).
- Tres dimensiones desnormalizadas: `DIM_CARRERA` (con `NOM_FACULTAD`, sin copo de nieve),
  `DIM_ESTUDIANTE` (SCD 1, matrícula válida más reciente) y `DIM_TIEMPO` (2000–2035, `AAAAMMDD`).
- Claves sustitutas SHA-256 deterministas (ver ADR 009) y miembro desconocido `-1` en cada
  dimensión (`DESCONOCIDO`, fecha `1000-01-01`). El hecho resuelve claves con `LEFT JOIN` y usa `-1`.
- Agregados `AGG_*` calculados solo desde el hecho unido a sus dimensiones.
- `CNT_CREDITOS` y `MTO_PAGO` son aditivas; `NUM_PROMEDIO` y `NUM_EDAD` se promedian.

## Consecuencias
Un solo proceso de negocio: no es galaxia. Si se agregan pagos o notas pasa a constelación.
