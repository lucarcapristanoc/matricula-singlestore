-- Arranque del registro de migraciones. Se ejecuta siempre (idempotente) y no se registra.
-- Requiere que la base CONTROL exista (001_bases.sql o creada por el administrador).
CREATE ROWSTORE REFERENCE TABLE IF NOT EXISTS {{CONTROL.CTL_MIGRACION}} (
    NUM_VERSION      DECIMAL(4,0)  NOT NULL,
    NOM_ARCHIVO      VARCHAR(100)  NOT NULL,
    COD_CHECKSUM     CHAR(64)      NOT NULL,
    COD_USU_MODIF    VARCHAR(255)  NOT NULL,
    FEC_APLICACION   DATETIME(6)   NOT NULL,
    PRIMARY KEY (NUM_VERSION)  -- PKY_MIGRACION
);
