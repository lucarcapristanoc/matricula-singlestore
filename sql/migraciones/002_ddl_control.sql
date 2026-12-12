-- CONTROL: trazabilidad de corridas, pasos, bitácora, calidad y rechazos.
-- Tablas pequeñas en ROWSTORE. CTL_EJECUCION y CTL_PROCESO tienen PK y UK sobre columnas
-- distintas: se crean como REFERENCE (sin shard key) para admitir ambas restricciones (ADR 010).

CREATE ROWSTORE REFERENCE TABLE IF NOT EXISTS {{CONTROL.CTL_EJECUCION}} (
    CLV_EJECUCION     BIGINT        NOT NULL AUTO_INCREMENT,
    COD_EJECUCION     VARCHAR(64)   NOT NULL,
    COD_PIPELINE      VARCHAR(30)   NOT NULL,
    COD_ESTADO        VARCHAR(20)   NOT NULL,
    FEC_INICIO        DATETIME(6)   NOT NULL,
    FEC_FIN           DATETIME(6)   NULL,
    CNT_LEIDAS        BIGINT        NULL,
    CNT_INSERTADAS    BIGINT        NULL,
    CNT_ACTUALIZADAS  BIGINT        NULL,
    CNT_RECHAZADAS    BIGINT        NULL,
    CNT_CONCILIADAS   BIGINT        NULL,
    PRIMARY KEY (CLV_EJECUCION),  -- PKY_EJECUCION
    UNIQUE KEY UKY_EJECUCION_COD_EJECUCION (COD_EJECUCION)
);

CREATE ROWSTORE REFERENCE TABLE IF NOT EXISTS {{CONTROL.CTL_PROCESO}} (
    CLV_PROCESO         BIGINT        NOT NULL,
    COD_PROCESO         VARCHAR(60)   NOT NULL,
    DES_PROCESO         VARCHAR(200)  NOT NULL,
    COD_CAPA            VARCHAR(20)   NOT NULL,
    COD_HERRAMIENTA     VARCHAR(20)   NOT NULL,
    NUM_ORDEN           DECIMAL(3,0)  NOT NULL,
    CLV_PROCESO_PADRE   BIGINT        NULL,  -- FKY_01_PROCESO_PROCESO (lógica)
    CLV_PROCESO_PREVIO  BIGINT        NULL,  -- FKY_02_PROCESO_PROCESO (lógica)
    IND_ACTIVO          CHAR(1)       NOT NULL,
    FEC_CARGA           DATETIME(6)   NOT NULL,
    PRIMARY KEY (CLV_PROCESO),  -- PKY_PROCESO
    UNIQUE KEY UKY_PROCESO_COD_PROCESO (COD_PROCESO)
);

CREATE ROWSTORE TABLE IF NOT EXISTS {{CONTROL.CTL_EJECUCION_PROCESO}} (
    CLV_EJECUCION    BIGINT         NOT NULL,  -- FKY_01_EJEC_PROCESO_EJECUCION (lógica)
    CLV_PROCESO      BIGINT         NOT NULL,  -- FKY_02_EJEC_PROCESO_PROCESO (lógica)
    COD_ESTADO       VARCHAR(20)    NOT NULL,
    FEC_INICIO       DATETIME(6)    NOT NULL,
    FEC_FIN          DATETIME(6)    NULL,
    CNT_DURACION_MS  BIGINT         NULL,
    CNT_FILAS        BIGINT         NULL,
    DES_MENSAJE      VARCHAR(4000)  NULL,
    PRIMARY KEY (CLV_EJECUCION, CLV_PROCESO),  -- PKY_EJECUCION_PROCESO
    SHARD KEY (CLV_EJECUCION)
);

CREATE ROWSTORE TABLE IF NOT EXISTS {{CONTROL.AUD_BITACORA}} (
    CLV_BITACORA     BIGINT         NOT NULL AUTO_INCREMENT,
    CLV_EJECUCION    BIGINT         NOT NULL,  -- FKY_BITACORA_EJECUCION (lógica)
    COD_CAPA         VARCHAR(20)    NOT NULL,
    COD_PROCESO      VARCHAR(60)    NOT NULL,
    COD_ESTADO       VARCHAR(20)    NOT NULL,
    CNT_FILAS        BIGINT         NULL,
    CNT_DURACION_MS  BIGINT         NULL,
    FEC_REGISTRO     DATETIME(6)    NOT NULL,
    DES_MENSAJE      VARCHAR(4000)  NULL,
    PRIMARY KEY (CLV_BITACORA),  -- PKY_BITACORA
    SHARD KEY (CLV_BITACORA),
    KEY IDX_BITACORA_EJECUCION (CLV_EJECUCION)
);

CREATE ROWSTORE TABLE IF NOT EXISTS {{CONTROL.CTL_CALIDAD}} (
    CLV_CALIDAD         BIGINT        NOT NULL AUTO_INCREMENT,
    CLV_EJECUCION       BIGINT        NOT NULL,  -- FKY_CALIDAD_EJECUCION (lógica)
    NOM_MODELO          VARCHAR(100)  NOT NULL,
    NOM_REGLA           VARCHAR(200)  NOT NULL,
    COD_RESULTADO       VARCHAR(10)   NOT NULL,
    CNT_FILAS_FALLIDAS  BIGINT        NULL,
    FEC_REGISTRO        DATETIME(6)   NOT NULL,
    PRIMARY KEY (CLV_CALIDAD),  -- PKY_CALIDAD
    SHARD KEY (CLV_CALIDAD),
    KEY IDX_CALIDAD_EJECUCION (CLV_EJECUCION)
);

CREATE ROWSTORE TABLE IF NOT EXISTS {{CONTROL.CTL_RECHAZO}} (
    CLV_RECHAZO         BIGINT       NOT NULL AUTO_INCREMENT,
    CLV_EJECUCION       BIGINT       NOT NULL,  -- FKY_RECHAZO_EJECUCION (lógica)
    COD_MOTIVO_RECHAZO  VARCHAR(30)  NOT NULL,
    CNT_FILAS           BIGINT       NOT NULL,
    FEC_REGISTRO        DATETIME(6)  NOT NULL,
    PRIMARY KEY (CLV_RECHAZO),  -- PKY_RECHAZO
    SHARD KEY (CLV_RECHAZO),
    KEY IDX_RECHAZO_EJECUCION (CLV_EJECUCION)
);

-- Catálogo de 17 pasos (16 del job de Dagster + carga_cli). Idempotente.
-- COD_HERRAMIENTA refleja la herramienta real en Helios (ADR 011): SQL = SQL versionado
-- ejecutado por Python en lugar de dbt; SINGLESTORE = carga por lotes (antes copy_into).
INSERT INTO {{CONTROL.CTL_PROCESO}}
    (CLV_PROCESO, COD_PROCESO, DES_PROCESO, COD_CAPA, COD_HERRAMIENTA, NUM_ORDEN,
     CLV_PROCESO_PADRE, CLV_PROCESO_PREVIO, IND_ACTIVO, FEC_CARGA)
VALUES
    (10, 'bronze_matricula', 'Asset Dagster: carga del CSV en BRONZE', 'BRONZE', 'DAGSTER', 1, NULL, NULL, '1', '2026-01-01 00:00:00'),
    (11, 'carga_lote', 'INSERT parametrizado por lotes de 1000 filas en STG_MATRICULA_CRUDA', 'BRONZE', 'SINGLESTORE', 2, 10, NULL, '1', '2026-01-01 00:00:00'),
    (20, 'dbt_build', 'Asset Dagster: transformaciones SILVER y GOLD (SQL equivalente a dbt build)', 'SILVER', 'DAGSTER', 3, NULL, 10, '1', '2026-01-01 00:00:00'),
    (21, 'lkp_carrera', 'Seed del catálogo de carreras', 'SILVER', 'PYTHON', 4, 20, NULL, '1', '2026-01-01 00:00:00'),
    (22, 'stg_matricula', 'Separación de los 16 campos de la línea cruda', 'SILVER', 'SQL', 5, 20, NULL, '1', '2026-01-01 00:00:00'),
    (23, 'tmp_matricula_validada', 'Tipado y motivo de rechazo por línea', 'SILVER', 'PYTHON', 6, 20, 22, '1', '2026-01-01 00:00:00'),
    (24, 'stg_matricula_depurada', 'Upsert deduplicado por COD_MATRICULA', 'SILVER', 'SQL', 7, 20, 23, '1', '2026-01-01 00:00:00'),
    (25, 'err_matricula', 'Rechazos por identidad de línea', 'SILVER', 'SQL', 8, 20, 23, '1', '2026-01-01 00:00:00'),
    (26, 'dim_carrera', 'Dimensión carrera (SCD 1)', 'GOLD', 'SQL', 9, 20, 21, '1', '2026-01-01 00:00:00'),
    (27, 'dim_estudiante', 'Dimensión estudiante (SCD 1)', 'GOLD', 'SQL', 10, 20, 24, '1', '2026-01-01 00:00:00'),
    (28, 'dim_tiempo', 'Dimensión tiempo 2000-2035', 'GOLD', 'PYTHON', 11, 20, NULL, '1', '2026-01-01 00:00:00'),
    (29, 'fact_matricula', 'Hecho matrícula', 'GOLD', 'SQL', 12, 20, 27, '1', '2026-01-01 00:00:00'),
    (30, 'agg_resumen_carrera', 'Agregado por carrera', 'GOLD', 'SQL', 13, 20, 29, '1', '2026-01-01 00:00:00'),
    (31, 'agg_resumen_semestre', 'Agregado por ciclo y semestre', 'GOLD', 'SQL', 14, 20, 29, '1', '2026-01-01 00:00:00'),
    (32, 'agg_matricula_diaria', 'Agregado diario', 'GOLD', 'SQL', 15, 20, 29, '1', '2026-01-01 00:00:00'),
    (40, 'calidad_matricula', 'Asset Dagster: calidad, rechazos y conciliación', 'CONTROL', 'DAGSTER', 16, NULL, 20, '1', '2026-01-01 00:00:00'),
    (50, 'carga_cli', 'Carga manual: python -m ingesta.cargar_bronze', 'BRONZE', 'PYTHON', 1, NULL, NULL, '1', '2026-01-01 00:00:00')
ON DUPLICATE KEY UPDATE
    COD_PROCESO = VALUES(COD_PROCESO),
    DES_PROCESO = VALUES(DES_PROCESO),
    COD_CAPA = VALUES(COD_CAPA),
    COD_HERRAMIENTA = VALUES(COD_HERRAMIENTA),
    NUM_ORDEN = VALUES(NUM_ORDEN),
    CLV_PROCESO_PADRE = VALUES(CLV_PROCESO_PADRE),
    CLV_PROCESO_PREVIO = VALUES(CLV_PROCESO_PREVIO),
    IND_ACTIVO = VALUES(IND_ACTIVO);

-- Fila INICIAL (clave 0). Si el motor asigna otro valor AUTO_INCREMENT, Python la corrige y
-- verifica en `control.registro.asegurar_ejecucion_inicial` (ADR 010).
INSERT IGNORE INTO {{CONTROL.CTL_EJECUCION}}
    (CLV_EJECUCION, COD_EJECUCION, COD_PIPELINE, COD_ESTADO, FEC_INICIO, FEC_FIN)
VALUES
    (0, 'INICIAL', 'matricula_medallion', 'EXITOSO', '2026-01-01 00:00:00', '2026-01-01 00:00:00');
