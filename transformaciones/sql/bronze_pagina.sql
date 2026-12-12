-- Paginación por clave (keyset) de las líneas crudas de una corrida.
SELECT NOM_ARCHIVO, NUM_FILA, DES_CONTENIDO, FEC_CARGA
FROM {{BRONZE.STG_MATRICULA_CRUDA}}
WHERE CLV_EJECUCION = %(clv_ejecucion)s
  AND (NOM_ARCHIVO > %(nom_archivo)s OR (NOM_ARCHIVO = %(nom_archivo)s AND NUM_FILA > %(num_fila)s))
ORDER BY NOM_ARCHIVO, NUM_FILA
LIMIT %(limite)s
