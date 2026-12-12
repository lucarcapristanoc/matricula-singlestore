-- GOLD: un único hecho ancho (ADR 015). Las dimensiones quedan como atributos degenerados del
-- hecho (carrera, estudiante sin datos personales, tiempo) y los agregados se calculan por
-- consulta. Se reconstruye en una copia `_NVO` y se publica por renombrado (ADR 013).
-- Grano: una fila por COD_MATRICULA. Claves CLV_* deterministas (comun.hashing / AAAAMMDD), -1
-- cuando el atributo es desconocido.
CREATE TABLE IF NOT EXISTS {{GOLD.FACT_MATRICULA}} (
    COD_MATRICULA   VARCHAR(255)   NOT NULL,
    CLV_ESTUDIANTE  BIGINT         NOT NULL,
    CLV_CARRERA     BIGINT         NOT NULL,
    CLV_TIEMPO      BIGINT         NOT NULL,
    COD_ESTUDIANTE  VARCHAR(255)   NULL,
    COD_SEXO        VARCHAR(255)   NULL,
    NUM_EDAD        DECIMAL(3,0)   NULL,
    NOM_FACULTAD    VARCHAR(255)   NOT NULL,
    NOM_CARRERA     VARCHAR(255)   NOT NULL,
    FEC_MATRICULA   DATE           NULL,
    ANN_CALENDARIO  DECIMAL(4,0)   NULL,
    MES_CALENDARIO  DECIMAL(2,0)   NULL,
    NUM_TRIMESTRE   DECIMAL(1,0)   NULL,
    NUM_DIA_SEMANA  DECIMAL(1,0)   NULL,
    IND_FIN_SEMANA  CHAR(1)        NULL,
    COD_CICLO       VARCHAR(255)   NULL,
    NUM_SEMESTRE    DECIMAL(2,0)   NULL,
    COD_ESTADO      VARCHAR(255)   NULL,
    CNT_CREDITOS    BIGINT         NULL,
    NUM_PROMEDIO    DECIMAL(5,2)   NULL,
    MTO_PAGO        DECIMAL(18,2)  NULL,
    COD_USU_MODIF   VARCHAR(255)   NOT NULL,
    FEC_MODIF       DATETIME(6)    NOT NULL,
    FEC_CARGA       DATETIME(6)    NOT NULL,
    COD_PIPELINE    VARCHAR(30)    NOT NULL,
    CLV_EJECUCION   BIGINT         NOT NULL,
    PRIMARY KEY (COD_MATRICULA),  -- PKY_MATRICULA
    SHARD KEY (COD_MATRICULA),
    SORT KEY (CLV_TIEMPO)
);
