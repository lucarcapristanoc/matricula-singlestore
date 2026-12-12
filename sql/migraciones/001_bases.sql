-- Cuatro bases por entorno. Requiere privilegios de administrador: se aplica solo con
-- `python -m ingesta.cargar_bronze --ddl --crear-bases`. El usuario del pipeline no debe tenerlos.
CREATE DATABASE IF NOT EXISTS {{BRONZE}};
CREATE DATABASE IF NOT EXISTS {{SILVER}};
CREATE DATABASE IF NOT EXISTS {{GOLD}};
CREATE DATABASE IF NOT EXISTS {{CONTROL}};
