-- Conteo en el motor (misma regla de CNT_CAMPOS que la vista STG_MATRICULA) para contrastar
-- con la validación Python. Lee BRONZE por CLV_EJECUCION.
SELECT
    COUNT(*) AS CNT_LINEAS,
    SUM(CASE WHEN (CASE WHEN DES_CONTENIDO IS NULL THEN 0
                        ELSE CHAR_LENGTH(DES_CONTENIDO) - CHAR_LENGTH(REPLACE(DES_CONTENIDO, ';', '')) + 1
                   END) <> 16 THEN 1 ELSE 0 END) AS CNT_ESTRUCTURA_INVALIDA
FROM {{BRONZE.STG_MATRICULA_CRUDA}}
WHERE CLV_EJECUCION = %(clv_ejecucion)s
