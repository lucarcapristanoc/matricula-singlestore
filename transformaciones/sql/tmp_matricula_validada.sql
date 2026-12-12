-- Tabla TEMPORARY de sesión (no cuenta en el límite de objetos del plan Free, ADR 015).
-- La crea `silver.validar_ejecucion`; la usan depuración, rechazos y pruebas SILVER en la
-- misma conexión. Desaparece al cerrar la conexión.
CREATE TEMPORARY TABLE {{SILVER.TMP_MATRICULA_VALIDADA}} (
    COD_MATRICULA       VARCHAR(255)   NULL,
    COD_ESTUDIANTE      VARCHAR(255)   NULL,
    COD_DNI             VARCHAR(255)   NULL,
    NOM_NOMBRES         VARCHAR(255)   NULL,
    NOM_APELLIDOS       VARCHAR(255)   NULL,
    COD_SEXO            VARCHAR(255)   NULL,
    FEC_NACIMIENTO      DATE           NULL,
    NOM_FACULTAD        VARCHAR(255)   NULL,
    NOM_CARRERA         VARCHAR(255)   NULL,
    NUM_SEMESTRE        DECIMAL(2,0)   NULL,
    COD_CICLO           VARCHAR(255)   NULL,
    CNT_CREDITOS        BIGINT         NULL,
    NUM_PROMEDIO        DECIMAL(5,2)   NULL,
    COD_ESTADO          VARCHAR(255)   NULL,
    FEC_MATRICULA       DATE           NULL,
    MTO_PAGO            DECIMAL(18,2)  NULL,
    NUM_EDAD            DECIMAL(3,0)   NULL,
    COD_MOTIVO_RECHAZO  VARCHAR(255)   NULL,
    DES_CONTENIDO       TEXT           NULL,
    NOM_ARCHIVO         VARCHAR(255)   NOT NULL,
    NUM_FILA            BIGINT         NOT NULL,
    CLV_EJECUCION       BIGINT         NOT NULL,
    FEC_CARGA           DATETIME(6)    NOT NULL,
    PRIMARY KEY (NOM_ARCHIVO, NUM_FILA),  -- PKY_MATRICULA_VALIDADA
    SHARD KEY (NOM_ARCHIVO, NUM_FILA)
)
