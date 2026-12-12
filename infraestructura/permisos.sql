-- Plantilla de permisos mínimos por entorno (ejecutar como administrador; comprobar la
-- sintaxis GRANT en la versión Helios antes de usar). Reemplazar DEV por PROD según el caso.
-- Las contraseñas se definen en el portal o con IDENTIFIED BY desde un gestor de secretos,
-- nunca en este archivo.

-- Migrador / pipeline (DDL de su base + DML). Sin privilegios globales.
GRANT SELECT, INSERT, CREATE, CREATE VIEW, ALTER ON MATRICULA_DEV_BRONZE.* TO 'usr_pipeline_dev'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, CREATE VIEW, ALTER, DROP ON MATRICULA_DEV_SILVER.* TO 'usr_pipeline_dev'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP ON MATRICULA_DEV_GOLD.* TO 'usr_pipeline_dev'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, CREATE VIEW, ALTER ON MATRICULA_DEV_CONTROL.* TO 'usr_pipeline_dev'@'%';
-- BRONZE sin UPDATE/DELETE/DROP: append-only también por permisos.

-- Dashboard: solo lectura de GOLD (agregados) y CONTROL. Sin acceso a BRONZE ni ERR.
GRANT SELECT ON MATRICULA_DEV_GOLD.AGG_RESUMEN_CARRERA TO 'usr_dashboard_dev'@'%';
GRANT SELECT ON MATRICULA_DEV_GOLD.AGG_RESUMEN_SEMESTRE TO 'usr_dashboard_dev'@'%';
GRANT SELECT ON MATRICULA_DEV_GOLD.AGG_MATRICULA_DIARIA TO 'usr_dashboard_dev'@'%';
GRANT SELECT ON MATRICULA_DEV_CONTROL.* TO 'usr_dashboard_dev'@'%';
