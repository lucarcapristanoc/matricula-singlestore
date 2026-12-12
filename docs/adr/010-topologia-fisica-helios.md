# ADR 010 — Topología física en SingleStore Helios

Estado: aceptada. Comprobada en la imagen local `singlestoredb-dev` (SingleStore 10.10, 2026-12-05);
**Modificada por [ADR 015](015-modelo-cinco-tablas-plan-free.md):** el tier compartido de Helios no admite ROWSTORE/REFERENCE ni UNIQUE secundarias; el DDL vigente es solo columnstore.
**pendiente de confirmar en Helios** (permisos, agregadores y límites de la cuenta).

## Decisión
| Tabla | Tipo | Shard / Sort key | Motivo |
|---|---|---|---|
| `STG_MATRICULA_CRUDA` | Columnstore | shard `(NOM_ARCHIVO, NUM_FILA)`, sort `(CLV_EJECUCION, NUM_FILA)` | Volumen; PK = identidad de línea. |
| `TMP_MATRICULA_VALIDADA`, `ERR_MATRICULA` | Columnstore | shard = PK, sort `CLV_EJECUCION` | Proceso por corrida. |
| `STG_MATRICULA_DEPURADA`, `FACT_MATRICULA` | Columnstore | shard `COD_MATRICULA` | Upsert por PK. |
| `DIM_ESTUDIANTE` | Columnstore | shard `CLV_ESTUDIANTE` | ~1 M filas; UK lógica. |
| `LKP_CARRERA`, `DIM_CARRERA`, `DIM_TIEMPO`, `AGG_*` | Rowstore REFERENCE | — | Pequeñas, replicadas, joins locales. |
| `CTL_EJECUCION`, `CTL_PROCESO`, `CTL_MIGRACION` | Rowstore REFERENCE | — | PK + UK sobre columnas distintas. |
| `CTL_EJECUCION_PROCESO`, `AUD_BITACORA`, `CTL_CALIDAD`, `CTL_RECHAZO` | Rowstore | shard = PK | Escrituras pequeñas frecuentes. |

- Tipos: `BIGINT` claves, `DECIMAL` montos/medidas, `DATETIME(6)` UTC, `TEXT` línea cruda, `VARCHAR` acotado.
- Sesión: `SET time_zone = '+00:00'` verificado; además los tiempos se envían como parámetros UTC.
- Fila `INICIAL` (clave 0): `INSERT IGNORE` explícito en la migración y verificación en Python
  (`asegurar_ejecucion_inicial`), que la corrige con `UPDATE` si el motor asignó otro AUTO_INCREMENT.

## Comprobado en SingleStore 10.10 (imagen dev local)
| Punto | Resultado |
|---|---|
| `SET time_zone = '+00:00'` | Se acepta, pero `@@session.time_zone` sigue mostrando `SYSTEM`. La verificación compara `NOW()` con `UTC_TIMESTAMP()`; los tiempos se envían igualmente como parámetros UTC. |
| `CREATE OR REPLACE VIEW` | **No admitido.** Se usa `DROP VIEW IF EXISTS` + `CREATE VIEW`. |
| Vista SILVER que lee BRONZE (otra base) | Funciona. |
| `AUTO_INCREMENT` en tablas REFERENCE | Funciona (claves no necesariamente consecutivas). |
| `INSERT` explícito de clave 0 en AUTO_INCREMENT | Funciona: `CLV_EJECUCION = 0` queda reservada. |
| `INSERT … SELECT` que lee la tabla destino (upsert de depurada) | Funciona; reintento y segunda corrida conciliados. |
| `CREATE TABLE … LIKE` y `ALTER TABLE … RENAME TO` calificados | Funcionan y conservan el tipo (columnstore / rowstore). |
| `SHA2` + `CONV` | Clave SQL idéntica a `comun.hashing.clave_hash`. |

## Riesgos a comprobar en Helios
La imagen dev es un solo nodo con el usuario `root`. En Helios falta confirmar:
1. `AUTO_INCREMENT` en REFERENCE con el usuario del pipeline y el agregador al que enruta el endpoint.
   Alternativa: CTL_EJECUCION rowstore distribuida con shard `CLV_EJECUCION` y unicidad de
   `COD_EJECUCION` comprobada en código.
2. Permisos mínimos de `infraestructura/permisos.sql` (en especial `CREATE`/`DROP`/`ALTER` en GOLD para
   el renombrado y `CREATE VIEW`).
3. Rendimiento con varias particiones y latencia de red (los tiempos locales no son benchmark Helios).
