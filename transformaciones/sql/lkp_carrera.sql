-- Catálogo de carreras como tabla TEMPORARY de sesión (ADR 015), cargado desde
-- transformaciones/seeds/lkp_carrera.csv. Lo usa la prueba relationships(nom_carrera).
CREATE TEMPORARY TABLE {{SILVER.LKP_CARRERA}} (
    NOM_FACULTAD  VARCHAR(255)  NOT NULL,
    NOM_CARRERA   VARCHAR(255)  NOT NULL,
    PRIMARY KEY (NOM_CARRERA)  -- UKY_CARRERA_NOM_CARRERA (clave natural)
)
