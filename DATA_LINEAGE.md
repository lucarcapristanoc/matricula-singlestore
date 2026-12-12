# Linaje y trazabilidad

> Modelo vigente (ADR 015): CSV → BRONZE.STG_MATRICULA_CRUDA → TMP (temporal) → SILVER.STG_MATRICULA_DEPURADA / ERR_MATRICULA → GOLD.FACT_MATRICULA (hecho ancho; LKP_CARRERA temporal aporta carrera y facultad). Control y bitácora en CONTROL.CTL_EVENTO. El diagrama siguiente describe el modelo de workspace dedicado.
```mermaid
flowchart LR
 CSV --> BRONZE --> STG --> TMP --> SILVER --> FACT --> AGG
 TMP --> ERR
 SILVER --> DIM_ESTUDIANTE --> FACT
 LKP_CARRERA --> DIM_CARRERA --> FACT
 DIM_TIEMPO --> FACT
 BRONZE -.-> CONTROL
 SILVER -.-> CONTROL
 FACT -.-> CONTROL
```
Identidad de línea: NOM_ARCHIVO + NUM_FILA; identidad de corrida: CLV_EJECUCION y COD_EJECUCION. Registrar SHA256, semilla, conteos y commit en manifiesto de ejecución. Conservar línea original y motivo de rechazo. FACT conserva código matrícula y auditoría; rastrear a SILVER y BRONZE por identidad de línea. Dimensiones SCD1 no preservan versiones históricas; reconstruir desde BRONZE cuando se requiera. Agregados se derivan exclusivamente de FACT y dimensiones. CTL_EJECUCION_PROCESO registra orden, estado y duración; AUD_BITACORA registra eventos. No exponer DNI en logs.
