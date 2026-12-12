# ADR 009 — Estándar de Modelamiento DW FISI-UNMSM (reemplaza ADR 005)

Estado: aceptada. Reglas completas en `DATA_STANDARDS.md`.

## Decisión
- Objetos `ppp_nombre` (prefijo de 3 letras; hechos `fact_`), tablas ≤ 25 caracteres.
- Columnas con prefijo de tipo (`clv_`, `cod_`, `nom_`, `des_`, `ann_`, `mes_`, `sem_`, `num_`,
  `fec_`, `mto_`, `cnt_`, `por_`, `ind_`), ≤ 18 caracteres.
- SQL en MAYÚSCULAS; YAML y nombres de archivo en minúsculas.
- Capas lógicas `BRONZE/SILVER/GOLD/CONTROL` → bases `MATRICULA_{DEV|PROD}_{CAPA}` (resueltas por
  `comun.identificadores.ResolutorCapas`; las plantillas SQL usan `{{CAPA.TABLA}}`).

## Excepciones documentadas
| Excepción | Motivo |
|---|---|
| Encabezado del CSV con nombres fuente (`ID_MATRICULA`, `DNI`, …) | Contrato externo; se estandariza en `STG_MATRICULA`. |
| `NUM_PROMEDIO` es `DECIMAL(5,2)` aunque `num_` es entero | Nombre heredado del contrato. |
| `CLV_CARRERA`, `CLV_ESTUDIANTE` por hash SHA-256 y no AUTO_INCREMENT | Una secuencia cambiaría las claves en cada reconstrucción completa. |
| Nombres `PKY_*` y FK `FKY_*` | SingleStore no nombra la PK y no aplica FK: quedan como comentario en el DDL; las FK se verifican con pruebas de calidad. |
| `UKY_ESTUDIANTE_COD_ESTUDIANTE` como índice no único | La UK no contiene la shard key (ADR 010); la unicidad se prueba en calidad. |
| Sufijos `_NVO` y `_ANT` en GOLD (≤ 25 caracteres) | Copias de publicación (ADR 013). |
| `CONTROL.CTL_MIGRACION` | Registro de checksum de migraciones (ADR 014). |
| `IDX_*` | Índices secundarios técnicos. |

## Equivalencias
`copy_into` → `carga_lote`; stage `STG_ARCHIVO_MATRICULA` → manifiesto local `data/manifiestos/<COD_EJECUCION>.json`;
`TIMESTAMP_NTZ` → `DATETIME(6)` UTC; `NUMBER(p,0)` → `DECIMAL(p,0)`; secuencias → `AUTO_INCREMENT`.

## Clave hash
SHA-256 del valor normalizado (NFC, sin espacios extremos) en UTF-8; primeros 15 dígitos hex a
entero positivo (< 2^60). SQL: `CAST(CONV(SUBSTRING(SHA2(TRIM(x),256),1,15),16,10) AS SIGNED)`.
Las colisiones se detectan por la PK (la inserción falla) y por `unique(nom_carrera / cod_estudiante)`.
