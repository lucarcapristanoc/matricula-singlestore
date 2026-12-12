# ADR 015 — Modelo de 5 tablas en el plan Free (Shared) de SingleStore Helios

Estado: aceptada (2026-12-12). Modifica ADR 006 (estrella), 010 (topología física), 013
(publicación GOLD) y 014 (control). Comprobada en Helios, tier compartido, SingleStore 10.10.

## Contexto
El workspace disponible es del plan **Free / Shared** (`cluster-12d431fa`, AWS US East 1).
Límites comprobados con el usuario del pipeline (2026-12-12):

| Límite | Efecto |
|---|---|
| Una sola base asignada (`db_…`), sin `CREATE DATABASE` | No caben las 4 bases por entorno (`MATRICULA_DEV_BRONZE`…). |
| Hay que indicar la base al conectar | Error 1046 sin base por defecto. |
| **Máximo 10 objetos por base, vistas incluidas** (las `TEMPORARY` no cuentan) | El diseño anterior necesitaba ~19 tablas + 3 vistas + copias `_NVO`/`_ANT` por entorno. |
| Solo columnstore (sin `ROWSTORE` ni `REFERENCE`) | Error 2864 en las tablas pequeñas de CONTROL, dimensiones y agregados. |
| `UNIQUE KEY` debe incluir la shard key | Error 1744 en `CTL_EJECUCION`, `CTL_PROCESO`, `DIM_CARRERA`. |
| `AUTO_INCREMENT` trata el 0 explícito como "generar" (`NO_AUTO_VALUE_ON_ZERO` se ignora) y no se puede actualizar la shard key | No se puede reservar `CLV_EJECUCION = 0` (INICIAL) con AUTO_INCREMENT. |

## Decisión
1. **Topología `BASE_UNICA`** (`MATRICULA_TOPOLOGIA=BASE_UNICA` + `SINGLESTORE_DATABASE`): las capas
   se conservan como prefijo del nombre físico dentro de la base asignada,
   `` `db`.`MATRICULA_DEV_SILVER__ERR_MATRICULA` ``. El SQL sigue usando `{{CAPA.TABLA}}` y la
   allowlist; con `BASES` (por defecto) nada cambia. Nombre físico ≤ 64 caracteres (comprobado).
2. **Un solo entorno en Helios: DEV.** El CD despliega en `dev` en cada push a `main`; PROD queda
   deshabilitado hasta tener un workspace dedicado.
3. **5 tablas persistentes por entorno**, todas columnstore:

| Capa | Tabla | Sustituye a |
|---|---|---|
| BRONZE | `STG_MATRICULA_CRUDA` | (sin cambios) |
| SILVER | `STG_MATRICULA_DEPURADA` | (sin cambios) |
| SILVER | `ERR_MATRICULA` | (sin cambios) |
| GOLD | `FACT_MATRICULA` (hecho ancho) | `DIM_CARRERA`, `DIM_ESTUDIANTE`, `DIM_TIEMPO`, `AGG_RESUMEN_CARRERA`, `AGG_RESUMEN_SEMESTRE`, `AGG_MATRICULA_DIARIA` |
| CONTROL | `CTL_EVENTO` (filas tipadas por `COD_TIPO`) | `CTL_EJECUCION`, `CTL_PROCESO`, `CTL_EJECUCION_PROCESO`, `AUD_BITACORA`, `CTL_CALIDAD`, `CTL_RECHAZO`, `CTL_MIGRACION` |

   - `TMP_MATRICULA_VALIDADA` y `LKP_CARRERA` pasan a **tablas `TEMPORARY` de sesión**
     (`transformaciones/sql/*.sql`): viven en la conexión de datos de `dbt_build`.
   - Vistas eliminadas (`SILVER.STG_MATRICULA`, `VIW_SECUENCIA_EJECUCION`, `VIW_RESUMEN_EJECUCION`):
     el conteo estructural ya se hace en `stg_matricula_conteo.sql` y el dashboard consulta `CTL_EVENTO`.
   - Agregados: se calculan por consulta sobre `FACT_MATRICULA` (dashboard).
   - Catálogo de pasos (`CTL_PROCESO`): constante `comun.constantes.PROCESOS` (11 pasos).
4. **Hecho ancho.** Grano: una fila por `COD_MATRICULA`. Conserva las claves `CLV_ESTUDIANTE`,
   `CLV_CARRERA` (SHA-256, `comun.hashing`) y `CLV_TIEMPO` (AAAAMMDD, 2000-2035; −1 desconocido) y
   añade atributos degenerados: carrera y facultad (del catálogo), `COD_ESTUDIANTE`, `COD_SEXO`,
   `NUM_EDAD` y año/mes/trimestre/día ISO/fin de semana. **No incluye datos personales** (DNI,
   nombres, apellidos, nacimiento): quedan solo en SILVER.
5. **Publicación** (ADR 013): se mantiene `_NVO` + renombrado, ahora de una sola tabla; en el pico
   hay 7 objetos (5 + `_NVO` + `_ANT`), dentro del límite de 10.
6. **CONTROL.** `CLV_EJECUCION` sin AUTO_INCREMENT: Python asigna `MAX + 1` y reserva 0 para INICIAL.
   Unicidad de `COD_EJECUCION` comprobada en código; la concurrencia la bloquean
   `verificar_sin_concurrencia` y la concurrencia 1 del job. Las migraciones se registran como
   filas `MIGRACION` (versión, archivo, checksum).
7. **Calidad.** Se conservan las reglas SILVER (incluida `relationships(nom_carrera)` contra el
   catálogo temporal). GOLD: unicidad y no nulos de la PK, filas y montos iguales a SILVER,
   consistencia de cada dimensión degenerada (una clave → un atributo) y aviso por claves −1.

Se preservan el grano, los 16 campos, los 12 motivos de rechazo y la conciliación exacta.

## Alternativas descartadas
- **Workspace Standard (dedicado):** sin recortes del modelo, pero de pago; recomendado para PROD.
- **Capas como prefijo sin reducir tablas:** imposible por el límite de 10 objetos.
- **Dimensiones/agregados como vistas:** las vistas cuentan en el límite.
- **DEV y PROD en la misma base (5 + 5):** sin margen para la copia `_NVO` de la publicación.

## Comprobado en Helios (DEV, 2026-12-12)
`python -m ingesta.cargar_bronze --ddl` crea las 5 tablas; `pytest -m integracion` (3 pruebas,
pipeline de 10 000 filas generadas): 10 106 leídas = 565 rechazadas + 9 454 depuradas + 87
duplicadas, conciliación exacta, 28/28 reglas de calidad en PASS, 5 objetos en la base.

## Consecuencias
- Las migraciones 002 y 006 se eliminaron y 004/005 cambiaron: una base con el modelo anterior
  debe recrearse (no hay migración de datos; BRONZE se recarga desde el CSV de origen).
- Se pierden las dimensiones conformadas como tablas y el historial de agregados; el modelo
  estrella del ADR 006 se recupera en un workspace dedicado restaurando sus tablas.
- `TMP_MATRICULA_VALIDADA` ya no persiste entre assets: `calidad_matricula` toma ganadoras y
  duplicadas del resultado de `dbt_build`.
