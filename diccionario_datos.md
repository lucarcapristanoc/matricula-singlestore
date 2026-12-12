> **Modelo de 5 tablas (ADR 015, plan Free de Helios).** En `MATRICULA_TOPOLOGIA=BASES` cada capa es una base `MATRICULA_{ENTORNO}_{CAPA}`; en `BASE_UNICA` las capas son prefijo del nombre físico dentro de la base asignada (`MATRICULA_DEV_SILVER__ERR_MATRICULA`). Los VARCHAR(255) son valores iniciales sujetos a perfilado. FK documentales, no DDL.

# Diccionario de datos

Nomenclatura: **Estándar de Modelamiento DW FISI-UNMSM**
([ADR 009](docs/adr/009-estandar-fisi.md)).

- **Objetos:** prefijo de tres letras (`stg_`, `tmp_`, `err_`, `lkp_`, `dim_`, `agg_`,
  `ctl_`, `aud_`, `viw_`, `seq_`); los hechos usan `fact_`. Tablas de 25 caracteres como
  máximo.
- **Columnas:** prefijo de tipo (`clv_`, `cod_`, `nom_`, `des_`, `ann_`, `mes_`, `sem_`,
  `num_`, `fec_`, `mto_`, `cnt_`, `por_`, `ind_`). Columnas de 18 caracteres como máximo.
- **Restricciones:** `pky_<tabla>`, `uky_<tabla>_<atributo>`, `fky_[nn_]<tabla>_<referencia>`.
  PK/UK físicas cuando compatibles con shard key; FK lógicas verificadas por tests.
- SingleStore Helios muestra los identificadores en MAYÚSCULAS. Las fechas y horas están en **UTC**.

Leyenda de la columna **Clave**: PK primaria, UK única, FK foránea. **Nulo**: `No` indica
`NOT NULL` (forzado por SingleStore Helios o por el contrato dbt).

## Resumen de tablas

| Esquema | Objeto | Tipo | Grano | Carga | Frecuencia |
|---|---|---|---|---|---|
| BRONZE | `STG_MATRICULA_CRUDA` | Tabla | Una línea del CSV | lotes parametrizados, append-only | Por corrida |
| SILVER | `TMP_MATRICULA_VALIDADA` | Tabla TEMPORARY de sesión | Una línea tipada con motivo de rechazo | Python | Por corrida |
| SILVER | `STG_MATRICULA_DEPURADA` | Tabla | Una matrícula válida (`COD_MATRICULA`) | SQL incremental (upsert) | Por corrida |
| SILVER | `ERR_MATRICULA` | Tabla | Una línea rechazada | SQL | Por corrida |
| SILVER | `LKP_CARRERA` | Tabla TEMPORARY de sesión | Una carrera | seed CSV | Por corrida |
| GOLD | `FACT_MATRICULA` | Hecho ancho | Una matrícula | SQL, `_NVO` + renombrado | Por corrida |
| CONTROL | `CTL_EVENTO` | Control y auditoría | Un evento tipado (`COD_TIPO`) | Python | Por evento |

Persistentes: **5** por entorno (las temporales no cuentan en el límite de 10 objetos del plan Free).
Sin vistas. Los agregados se calculan por consulta sobre `FACT_MATRICULA` y el catálogo de pasos
está en `comun.constantes.PROCESOS` ([ADR 015](docs/adr/015-modelo-cinco-tablas-plan-free.md)).

**Retención:** BRONZE es append-only y no se trunca en PROD. Para reprocesar se filtra
por `CLV_EJECUCION`. SILVER y GOLD se reconstruyen desde BRONZE.

## Archivo de origen (`data/landing/matricula.csv`)

Separador `;`, con encabezado. El encabezado es el contrato del sistema fuente y no sigue
el estándar del DW; los nombres se estandarizan en `SILVER.STG_MATRICULA`:

| # | Campo origen | Columna estándar | # | Campo origen | Columna estándar |
|---|---|---|---|---|---|
| 1 | `ID_MATRICULA` | `COD_MATRICULA` | 9 | `CARRERA` | `NOM_CARRERA` |
| 2 | `COD_ESTUDIANTE` | `COD_ESTUDIANTE` | 10 | `SEMESTRE` | `NUM_SEMESTRE` |
| 3 | `DNI` | `COD_DNI` | 11 | `CICLO` | `COD_CICLO` |
| 4 | `NOMBRES` | `NOM_NOMBRES` | 12 | `CREDITOS` | `CNT_CREDITOS` |
| 5 | `APELLIDOS` | `NOM_APELLIDOS` | 13 | `PROMEDIO` | `NUM_PROMEDIO` |
| 6 | `SEXO` | `COD_SEXO` | 14 | `ESTADO` | `COD_ESTADO` |
| 7 | `FECHA_NACIMIENTO` | `FEC_NACIMIENTO` | 15 | `FECHA_MATRICULA` | `FEC_MATRICULA` |
| 8 | `FACULTAD` | `NOM_FACULTAD` | 16 | `MONTO_PAGO` | `MTO_PAGO` |

## BRONZE

### `BRONZE.STG_MATRICULA_CRUDA`
PK `PKY_MATRICULA_CRUDA (NOM_ARCHIVO, NUM_FILA)` · FK `FKY_MATRICULA_CRUDA_EJECUCION → CONTROL.CTL_EJECUCION`

| Columna | Tipo | Nulo | Clave | Descripción |
|---|---|---|---|---|
| `DES_CONTENIDO` | TEXT | Sí | | Línea completa del CSV, sin modificar. |
| `NOM_ARCHIVO` | VARCHAR(255) | No | PK | Identidad lógica del archivo (`nombre lógico asignado por Python`). |
| `NUM_FILA` | BIGINT | No | PK | Fila dentro del archivo (`ordinal físico asignado por Python`). |
| `COD_USU_MODIF` | VARCHAR(255) | No | | Usuario de SingleStore Helios que cargó la fila (por defecto `CURRENT_USER()`). |
| `FEC_CARGA` | DATETIME(6) | No | | Momento de la carga (UTC). |
| `COD_PIPELINE` | VARCHAR(30) | No | | `matricula_medallion`. |
| `CLV_EJECUCION` | BIGINT | No | FK | Corrida que cargó la fila. |

## SILVER

### `SILVER.TMP_MATRICULA_VALIDADA` · TEMPORARY de sesión

Se crea en la conexión de datos de `dbt_build` (`transformaciones/sql/tmp_matricula_validada.sql`) y desaparece al cerrarla.
Todas las líneas de BRONZE, válidas y rechazadas. Tiene las mismas columnas tipadas que
`STG_MATRICULA_DEPURADA`, más `COD_MOTIVO_RECHAZO` (VARCHAR(255), NULL si la fila es válida) y
`DES_CONTENIDO`.

### `SILVER.STG_MATRICULA_DEPURADA` · incremental (upsert por `COD_MATRICULA`)
PK `PKY_MATRICULA_DEPURADA (COD_MATRICULA)`

| Columna | Tipo | Nulo | Clave | Descripción / dominio |
|---|---|---|---|---|
| `COD_MATRICULA` | VARCHAR(255) | No | PK | Código de negocio de la matrícula. Único. |
| `COD_ESTUDIANTE` | VARCHAR(255) | Sí | | Código universitario. |
| `COD_DNI` | VARCHAR(255) | Sí | | 8 dígitos. Dato personal. |
| `NOM_NOMBRES` | VARCHAR(255) | Sí | | Formato título, sin espacios dobles. Dato personal. |
| `NOM_APELLIDOS` | VARCHAR(255) | Sí | | Formato título, sin espacios dobles. Dato personal. |
| `COD_SEXO` | VARCHAR(255) | Sí | | `M` o `F`. |
| `FEC_NACIMIENTO` | DATE | Sí | | Desde `DD/MM/YYYY` o `YYYY-MM-DD`. |
| `NOM_FACULTAD` | VARCHAR(255) | Sí | | Mayúsculas, sin espacios dobles. |
| `NOM_CARRERA` | VARCHAR(255) | Sí | | Mayúsculas; existe en `LKP_CARRERA`. |
| `NUM_SEMESTRE` | DECIMAL(2,0) | Sí | | 1 a 12. |
| `COD_CICLO` | VARCHAR(255) | Sí | | Ciclo académico (`2026-I`). |
| `CNT_CREDITOS` | BIGINT | Sí | | 0 a 30. |
| `NUM_PROMEDIO` | DECIMAL(5,2) | Sí | | 0 a 20; se acepta coma decimal en origen. Excepción al prefijo `num_`. |
| `COD_ESTADO` | VARCHAR(255) | Sí | | `MATRICULADO`, `RETIRADO` o `EGRESADO`. |
| `FEC_MATRICULA` | DATE | Sí | | Fecha de matrícula. |
| `MTO_PAGO` | DECIMAL(18,2) | Sí | | Soles, mayor o igual a 0. |
| `NUM_EDAD` | DECIMAL(3,0) | Sí | | Años cumplidos a la fecha de matrícula (15 a 70). |
| `NOM_ARCHIVO` | VARCHAR(255) | Sí | | Linaje hacia BRONZE. |
| `NUM_FILA` | BIGINT | Sí | | Linaje hacia BRONZE. |
| `CLV_EJECUCION` | BIGINT | Sí | | Corrida que cargó la fila en BRONZE. |
| `FEC_CARGA` | DATETIME(6) | Sí | | Momento de la carga en BRONZE; marca de agua del incremental. |

Ante duplicados de `COD_MATRICULA` se conserva la carga más reciente.

### `SILVER.ERR_MATRICULA`
PK `PKY_ERR_MATRICULA (NOM_ARCHIVO, NUM_FILA)`

| Columna | Tipo | Nulo | Clave | Descripción |
|---|---|---|---|---|
| `DES_CONTENIDO` | TEXT | Sí | | Línea original. |
| `COD_MOTIVO_RECHAZO` | VARCHAR(255) | No | | Primera regla incumplida (ver reglas de calidad). |
| `NOM_ARCHIVO` | VARCHAR(255) | No | PK | Archivo (lote) de origen. |
| `NUM_FILA` | BIGINT | No | PK | Fila dentro del archivo. |
| `CLV_EJECUCION` | BIGINT | Sí | | Corrida que cargó la línea. |
| `FEC_CARGA` | DATETIME(6) | Sí | | Momento de la carga en BRONZE. |

### `SILVER.LKP_CARRERA` · TEMPORARY de sesión (seed `transformaciones/seeds/lkp_carrera.csv`)

| Columna | Tipo | Nulo | Clave | Descripción |
|---|---|---|---|---|
| `NOM_FACULTAD` | VARCHAR(255) | No | | Facultad en mayúsculas. |
| `NOM_CARRERA` | VARCHAR(255) | No | UK | Carrera en mayúsculas (clave natural). |

El generador usa el mismo archivo para producir carreras válidas.

### Reglas de calidad (`COD_MOTIVO_RECHAZO`, en orden de evaluación)

| Motivo | Regla |
|---|---|
| `ESTRUCTURA_INVALIDA` | `CNT_CAMPOS` distinto de 16 (incluye líneas vacías). |
| `ID_NULO` | `COD_MATRICULA` vacío. |
| `DNI_INVALIDO` | `COD_DNI` no tiene 8 dígitos. |
| `FECHA_NAC_INVALIDA` / `FECHA_MAT_INVALIDA` | No interpretable como `DD/MM/YYYY` ni `YYYY-MM-DD`. |
| `SEXO_INVALIDO` | Distinto de M o F tras normalizar. |
| `ESTADO_INVALIDO` | No es MATRICULADO, RETIRADO ni EGRESADO tras `TRIM` y `UPPER`. |
| `SEMESTRE_INVALIDO` | Fuera de 1 a 12 o no entero. |
| `CREDITOS_INVALIDOS` | Fuera de 0 a 30 o no entero. |
| `PROMEDIO_INVALIDO` | Fuera de 0 a 20 o no numérico. |
| `MONTO_INVALIDO` | Negativo, vacío o no numérico. |
| `EDAD_INVALIDA` | Menor de 15 o mayor de 70 años al matricularse. |

## GOLD

Un único **hecho ancho** (ADR 015): las dimensiones de carrera, estudiante y tiempo son
atributos degenerados del hecho y los agregados se calculan por consulta. Sin datos personales
(DNI, nombres, apellidos y nacimiento quedan en SILVER).

### `GOLD.FACT_MATRICULA` · hecho transaccional ancho
PK `PKY_MATRICULA (COD_MATRICULA)`

**Grano:** una matrícula. **Unicidad de negocio:** `COD_MATRICULA`.
**Actualización:** reconstrucción completa desde `STG_MATRICULA_DEPURADA` en `FACT_MATRICULA_NVO`,
pruebas de calidad y publicación por renombrado.

| Columna | Tipo | Nulo | Clave | Descripción | Aditividad |
|---|---|---|---|---|---|
| `COD_MATRICULA` | VARCHAR(255) | No | PK | Dimensión degenerada. | — |
| `CLV_ESTUDIANTE` | BIGINT | No | | `SHA-256(COD_ESTUDIANTE)`; -1 si falta. | — |
| `CLV_CARRERA` | BIGINT | No | | `SHA-256(NOM_CARRERA)` si está en el catálogo; si no, -1. | — |
| `CLV_TIEMPO` | BIGINT | No | | `AAAAMMDD` de la fecha de matrícula (2000-2035); si no, -1. | — |
| `COD_ESTUDIANTE` | VARCHAR(255) | Sí | | Código universitario. | — |
| `COD_SEXO` | VARCHAR(255) | Sí | | `M` o `F`. | — |
| `NUM_EDAD` | DECIMAL(3,0) | Sí | | Edad a la fecha de matrícula. | No aditiva (promediar) |
| `NOM_FACULTAD` | VARCHAR(255) | No | | Del catálogo; `DESCONOCIDO` si la carrera no está. | — |
| `NOM_CARRERA` | VARCHAR(255) | No | | Del catálogo; `DESCONOCIDO` si no está. | — |
| `FEC_MATRICULA` | DATE | Sí | | Fecha de matrícula. | — |
| `ANN_CALENDARIO` | DECIMAL(4,0) | Sí | | Año. | — |
| `MES_CALENDARIO` | DECIMAL(2,0) | Sí | | Mes (1 a 12). | — |
| `NUM_TRIMESTRE` | DECIMAL(1,0) | Sí | | 1 a 4. | — |
| `NUM_DIA_SEMANA` | DECIMAL(1,0) | Sí | | Día ISO (1 = lunes). | — |
| `IND_FIN_SEMANA` | CHAR(1) | Sí | | `1` sábado o domingo, `0` en otro caso. | — |
| `COD_CICLO` | VARCHAR(255) | Sí | | Ciclo académico. | — |
| `NUM_SEMESTRE` | DECIMAL(2,0) | Sí | | Semestre (1 a 12). | — |
| `COD_ESTADO` | VARCHAR(255) | Sí | | Estado de la matrícula. | — |
| `CNT_CREDITOS` | BIGINT | Sí | | Créditos matriculados. | Aditiva |
| `NUM_PROMEDIO` | DECIMAL(5,2) | Sí | | Promedio ponderado. | No aditiva (promediar) |
| `MTO_PAGO` | DECIMAL(18,2) | Sí | | Monto pagado en soles. | Aditiva |
| `COD_USU_MODIF` | VARCHAR(255) | No | | Usuario técnico que escribió la fila. | — |
| `FEC_MODIF` | DATETIME(6) | No | | Última modificación (UTC). | — |
| `FEC_CARGA` | DATETIME(6) | No | | Inserción de la fila (UTC). | — |
| `COD_PIPELINE` | VARCHAR(30) | No | | `matricula_medallion`. | — |
| `CLV_EJECUCION` | BIGINT | No | | Corrida que cargó la fila en BRONZE (0 = INICIAL). | — |

Agregados por consulta (sustituyen a `AGG_*`): por carrera, `COUNT(*)`, retirados / total
(`POR_RETIRO`, se recalcula y no se suma), `AVG(NUM_PROMEDIO)` y `SUM(MTO_PAGO)`; por día,
`COUNT(*)` agrupado por `FEC_MATRICULA` (ver `monitoreo/app_streamlit.py`).

## CONTROL

### `CONTROL.CTL_EVENTO`
PK `PKY_EVENTO (CLV_EVENTO)` · índice hash `IDX_EVENTO_COD_EJECUCION (COD_EJECUCION)`

Una sola tabla con filas tipadas por `COD_TIPO` (ADR 015). Columnstore; `CLV_EVENTO` es
`AUTO_INCREMENT`, `CLV_EJECUCION` la asigna Python (`MAX + 1`, 0 = `INICIAL`).

| `COD_TIPO` | Sustituye a | Columnas usadas |
|---|---|---|
| `EJECUCION` | `CTL_EJECUCION` | `CLV_EJECUCION`, `COD_EJECUCION` (único, comprobado en código), `COD_PIPELINE`, `COD_ESTADO` (`INICIADO`, `EXITOSO`, `FALLIDO`; un `FALLIDO` no se sobrescribe), `FEC_INICIO`, `FEC_FIN`, `CNT_LEIDAS`, `CNT_INSERTADAS`, `CNT_ACTUALIZADAS`, `CNT_RECHAZADAS`, `CNT_CONCILIADAS` |
| `PASO` | `CTL_EJECUCION_PROCESO` | Una fila por (`CLV_EJECUCION`, `COD_PROCESO`): `COD_CAPA`, `COD_ESTADO`, `FEC_INICIO`, `FEC_FIN`, `CNT_DURACION_MS`, `CNT_FILAS`, `DES_MENSAJE` |
| `BITACORA` | `AUD_BITACORA` | Un cambio de estado: `COD_CAPA`, `COD_PROCESO`, `COD_ESTADO`, `CNT_FILAS`, `CNT_DURACION_MS`, `FEC_REGISTRO`, `DES_MENSAJE` (sin datos personales) |
| `CALIDAD` | `CTL_CALIDAD` | `NOM_MODELO`, `NOM_REGLA`, `COD_ESTADO` (`PASS`, `FAIL`, `WARN`), `CNT_FILAS` (filas que incumplen) |
| `RECHAZO` | `CTL_RECHAZO` | `COD_MOTIVO_RECHAZO`, `CNT_FILAS` |
| `MIGRACION` | `CTL_MIGRACION` | `NUM_VERSION`, `COD_PROCESO` (archivo), `COD_CHECKSUM`, `COD_USU_MODIF` (con `CLV_EJECUCION = 0`) |

Todas las filas tienen `FEC_REGISTRO` (UTC).

**Catálogo de pasos** (antes `CTL_PROCESO`, ahora `comun.constantes.PROCESOS`):

| Orden | `CLV_PROCESO` | `COD_PROCESO` | Padre | Previo | Herramienta |
|---|---|---|---|---|---|
| 1 | 10 | `bronze_matricula` | — | — | DAGSTER |
| 2 | 11 | `carga_lote` | `bronze_matricula` | — | SINGLESTORE |
| 3 | 20 | `dbt_build` | — | `bronze_matricula` | DAGSTER |
| 4 | 21 | `lkp_carrera` | `dbt_build` | — | PYTHON |
| 5 | 22 | `stg_matricula` | `dbt_build` | — | SQL |
| 6 | 23 | `tmp_matricula_validada` | `dbt_build` | `stg_matricula` | PYTHON |
| 7 | 24 | `stg_matricula_depurada` | `dbt_build` | `tmp_matricula_validada` | SQL |
| 8 | 25 | `err_matricula` | `dbt_build` | `tmp_matricula_validada` | SQL |
| 9 | 29 | `fact_matricula` | `dbt_build` | `stg_matricula_depurada` | SQL |
| 10 | 40 | `calidad_matricula` | — | `dbt_build` | DAGSTER |
| 1 | 50 | `carga_cli` | — | — | PYTHON |

Secuencia de una corrida:

```sql
SELECT COD_PROCESO, COD_ESTADO, FEC_INICIO, FEC_FIN, CNT_DURACION_MS, CNT_FILAS
FROM CONTROL.CTL_EVENTO
WHERE COD_TIPO = 'PASO'
  AND CLV_EJECUCION = (SELECT MAX(CLV_EJECUCION) FROM CONTROL.CTL_EVENTO WHERE COD_TIPO = 'EJECUCION')
ORDER BY FEC_INICIO;
```
