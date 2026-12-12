# matricula-singlestore

Pipeline medallion (BRONZE → SILVER → GOLD + CONTROL) sobre SingleStore Helios para matrícula
universitaria sintética: generador reproducible, carga por lotes, validación y deduplicación,
esquema estrella, calidad como código, orquestación Dagster y monitoreo Streamlit.

**Estado:** implementado y probado de punta a punta contra SingleStore 10.10 en la imagen Docker
`singlestoredb-dev` (local). **No se ha ejecutado contra SingleStore Helios**: faltan credenciales DEV.

## Documentación
Comenzar por [ARQUITECTURA_SINGLESTORE_HELIOS.md](ARQUITECTURA_SINGLESTORE_HELIOS.md); luego
[arquitectura.md](arquitectura.md), [diccionario_datos.md](diccionario_datos.md), los controles
(DATA_QUALITY, DATA_LINEAGE, DATA_STANDARDS, SECURITY) y las decisiones en [docs/adr/](docs/adr/).
Integración y despliegue: INTEGRACION_GITHUB_SINGLESTORE.md, GITHUB_SINGLESTORE_SECRETS_VARIABLES.md, DEPLOYMENT.md.

## Estructura
| Ruta | Contenido |
|---|---|
| `generador/generar_matricula.py` | CSV sintético reproducible + `_resumen.json` |
| `ingesta/bronze.py`, `ingesta/cargar_bronze.py` | Carga append-only por lotes, reintento por PK, CLI (`carga_cli`, `--ddl`) |
| `ingesta/migraciones.py`, `sql/` | Migraciones DDL numeradas con checksum |
| `transformaciones/validacion.py` | 12 reglas de rechazo (función pura) |
| `transformaciones/silver.py`, `gold.py`, `sql/` | SILVER por `CLV_EJECUCION`; GOLD en `_NVO` y publicación |
| `transformaciones/seeds/lkp_carrera.csv` | Catálogo de carreras (única fuente de verdad) |
| `calidad/` | Pruebas equivalentes a dbt y conciliación |
| `control/registro.py` | CTL_EVENTO: corridas, pasos, bitácora, calidad, rechazos (ADR 015) |
| `orquestacion/` | Pasos del pipeline y definiciones Dagster |
| `monitoreo/app_streamlit.py` | Dashboard de solo lectura |
| `infraestructura/` | Manifiesto de recursos y plantilla de permisos |
| `.github/workflows/` | CI (PR) y CD (main / manual) |

## Uso local
```bash
uv sync --locked --all-extras
uv run ruff check . && uv run pytest -m "not integracion"
uv run python -m generador.generar_matricula --filas 10000 --semilla 42
```

Con `.env` (copiar de `.env.example`; nunca versionarlo):
```bash
uv run python -m ingesta.cargar_bronze --ddl                  # migraciones (--crear-bases si es administrador)
uv run python -m ingesta.cargar_bronze --archivo data/landing/matricula.csv   # BRONZE + SILVER + GOLD + calidad
DAGSTER_HOME=$PWD/.dagster_home uv run dagster dev -m orquestacion.definiciones   # copiar orquestacion/dagster.yaml a DAGSTER_HOME
uv run streamlit run monitoreo/app_streamlit.py
uv run pytest -m integracion                                   # solo DEV autorizado
```

## Prueba local con SingleStore en Docker
Sin Helios se puede usar la imagen de desarrollo (solo en `127.0.0.1`; contraseña fuera del repositorio):
```bash
docker run -d --name matricula-s2-dev -e ROOT_PASSWORD="<secreto>" -p 127.0.0.1:3306:3306   ghcr.io/singlestore-labs/singlestoredb-dev:latest
# .env: SINGLESTORE_HOST=127.0.0.1, SINGLESTORE_USER=root, SINGLESTORE_SSL_MODE=DESACTIVADO_LOCAL
```
`DESACTIVADO_LOCAL` (sin TLS) solo se acepta con host local y entorno DEV; Helios exige `VERIFY_IDENTITY`.

## Resultados (2026-12-05, Windows, Python 3.11)
- ruff sin hallazgos; pytest 87 aprobadas (+3 de integración DEV); `dagster definitions validate` correcto.
- Motor: SingleStore 10.10 (imagen dev, un nodo). Hallazgos aplicados en ADR 010
  (`CREATE OR REPLACE VIEW` no admitido; `@@time_zone` muestra `SYSTEM`).
- 10 000 registros: pipeline completo en 17 s; 16 pasos EXITOSO; 57/57 pruebas PASS; 10 106 leídas =
  565 rechazadas + 9 454 ganadoras + 87 duplicadas. Reintento de la misma identidad: 0 insertadas,
  10 106 verificadas. Segunda corrida del mismo archivo: 9 454 actualizadas, conciliación exacta.
- 1 000 000 registros (1 011 146 líneas): **4 min 00 s** en total; EXITOSO; 57/57 PASS; rechazos 54 982
  (= esperados por el generador), tasa 5,44 %; 946 549 ganadoras (937 095 insertadas + 9 454
  actualizadas sobre la prueba de 10 mil), 9 615 duplicadas; conciliación exacta; 0 FK huérfanas.
  Tiempos por paso: carga BRONZE 49 s, validación Python (TMP) 146 s, upsert SILVER 13 s,
  DIM_ESTUDIANTE 11 s, FACT 7 s, resto < 1 s cada uno.

Son tiempos de un contenedor local de un nodo, no un benchmark de Helios. El cuello de botella es la
validación en Python con ida y vuelta de 1 M filas (candidato a optimizar con lotes mayores o en paralelo).

**Helios plan Free, modelo de 5 tablas (ADR 015, 2026-12-12, DEV):** 10 000 registros: 10 106 leídas =
565 rechazadas + 9 454 depuradas + 87 duplicadas, conciliación exacta, 28/28 pruebas PASS, 5 objetos en la base.
Los resultados anteriores corresponden al modelo de 19 tablas en la imagen local.

## Pendiente (requiere cuenta Helios)
Crear workspace y bases en Helios, aplicar `infraestructura/permisos.sql` con usuarios de servicio,
repetir 10 mil y 1 millón en DEV (riesgos restantes en ADR 010), probar el adaptador dbt (ADR 011)
y el proveedor Terraform.
