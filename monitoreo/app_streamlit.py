"""Dashboard de monitoreo (solo lectura, solo agregados; sin datos personales).

    streamlit run monitoreo/app_streamlit.py

Usa SINGLESTORE_LECTURA_USER / SINGLESTORE_LECTURA_PASSWORD (permiso SELECT). Muestra la
última corrida publicada (EXITOSO); si hay una corrida INICIADA, avisa de mantenimiento
porque GOLD puede estar en reconstrucción (no hay atomicidad entre bases).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comun.conexion import conectar  # noqa: E402
from comun.config import cargar_configuracion  # noqa: E402

COLOR_SERIE = "#257de0"  # slot 1 de la paleta de referencia (una sola serie por gráfico)

st.set_page_config(page_title="Matrícula · Monitoreo", layout="wide")


@st.cache_resource
def _config():
    return cargar_configuracion(lectura=True)


@st.cache_data(ttl=60, show_spinner=False)
def consultar(sql_plantilla: str, parametros: tuple = ()) -> pd.DataFrame:
    config = _config()
    sql = config.resolutor.renderizar(sql_plantilla)
    cx = conectar(config, lectura=True)
    try:
        with cx.cursor() as cur:
            cur.execute(sql, parametros or None)
            columnas = [d[0] for d in cur.description]
            return pd.DataFrame(list(cur.fetchall()), columns=columnas)
    finally:
        cx.close()


def seguro(sql: str, parametros: tuple = ()) -> pd.DataFrame | None:
    try:
        return consultar(sql, parametros)
    except Exception as error:  # GOLD puede estar en renombrado durante la publicación
        st.warning(f"Consulta no disponible ({type(error).__name__}). Reintentar en unos minutos.")
        return None


st.title("Pipeline de matrícula · SingleStore Helios")

try:
    _config()
except Exception as error:
    st.error(f"Configuración de lectura incompleta: {error}")
    st.stop()

en_curso = seguro("SELECT COD_EJECUCION, FEC_INICIO FROM {{CONTROL.CTL_EJECUCION}} WHERE COD_ESTADO = 'INICIADO'")
if en_curso is not None and not en_curso.empty:
    st.info(f"Mantenimiento: corrida {en_curso.iloc[0]['COD_EJECUCION']} en curso desde "
            f"{en_curso.iloc[0]['FEC_INICIO']} UTC. GOLD muestra la última versión publicada.")

resumen = seguro(
    "SELECT * FROM {{CONTROL.VIW_RESUMEN_EJECUCION}} ORDER BY FEC_INICIO DESC LIMIT 20"
)
if resumen is None or resumen.empty:
    st.write("Aún no hay corridas registradas.")
    st.stop()

publicadas = resumen[resumen["COD_ESTADO"] == "EXITOSO"]
ultima = publicadas.iloc[0] if not publicadas.empty else resumen.iloc[0]
leidas = int(ultima["CNT_LEIDAS"] or 0)
rechazadas = int(ultima["CNT_RECHAZADAS"] or 0)
tasa = rechazadas / leidas if leidas else None

st.subheader(f"Última corrida {'publicada' if ultima['COD_ESTADO'] == 'EXITOSO' else ultima['COD_ESTADO'].lower()}")
st.caption(f"{ultima['COD_EJECUCION']} · inicio {ultima['FEC_INICIO']} UTC · {ultima['CNT_DURACION_SEG']} s")
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Líneas leídas", f"{leidas:,}")
k2.metric("Insertadas en SILVER", f"{int(ultima['CNT_INSERTADAS'] or 0):,}")
k3.metric("Rechazadas", f"{rechazadas:,}")
k4.metric("Tasa de rechazo", "sin datos" if tasa is None else f"{tasa:.2%}",
          help="Umbral máximo 10 %; por encima se bloquea la publicación")
conciliada = ultima["CNT_CONCILIADAS"] is not None and int(ultima["CNT_CONCILIADAS"]) == leidas
k5.metric("Conciliación", "✔ exacta" if conciliada else "✖ revisar")

clv = int(ultima["CLV_EJECUCION"])
col_izq, col_der = st.columns(2)
with col_izq:
    st.markdown("**Rechazos por motivo** (última corrida)")
    rech = seguro("SELECT COD_MOTIVO_RECHAZO AS MOTIVO, CNT_FILAS AS FILAS FROM {{CONTROL.CTL_RECHAZO}} "
                  "WHERE CLV_EJECUCION = %s ORDER BY CNT_FILAS DESC", (clv,))
    if rech is not None and not rech.empty:
        st.bar_chart(rech, x="MOTIVO", y="FILAS", color=COLOR_SERIE, horizontal=True)
with col_der:
    st.markdown("**Secuencia de pasos**")
    pasos = seguro("SELECT NUM_ORDEN, COD_PROCESO, COD_PROCESO_PADRE, COD_ESTADO, CNT_DURACION_MS, CNT_FILAS "
                   "FROM {{CONTROL.VIW_SECUENCIA_EJECUCION}} WHERE CLV_EJECUCION = %s ORDER BY NUM_ORDEN", (clv,))
    if pasos is not None:
        st.dataframe(pasos, hide_index=True, width="stretch")

st.markdown("**Matrículas por carrera** (GOLD publicado)")
carreras = seguro("SELECT NOM_CARRERA, CNT_MATRICULAS, POR_RETIRO, NUM_PROMEDIO, MTO_INGRESOS "
                  "FROM {{GOLD.AGG_RESUMEN_CARRERA}} WHERE CLV_CARRERA <> -1 ORDER BY CNT_MATRICULAS DESC")
if carreras is not None and not carreras.empty:
    st.bar_chart(carreras.head(15), x="NOM_CARRERA", y="CNT_MATRICULAS", color=COLOR_SERIE, horizontal=True)
    with st.expander("Tabla completa por carrera"):
        st.dataframe(carreras, hide_index=True, width="stretch")

st.markdown("**Matrículas por día** (GOLD publicado)")
diaria = seguro("SELECT FEC_MATRICULA, CNT_MATRICULAS FROM {{GOLD.AGG_MATRICULA_DIARIA}} "
                "WHERE CLV_TIEMPO <> -1 ORDER BY FEC_MATRICULA")
if diaria is not None and not diaria.empty:
    st.line_chart(diaria, x="FEC_MATRICULA", y="CNT_MATRICULAS", color=COLOR_SERIE)

st.markdown("**Pruebas de calidad** (última corrida)")
calidad = seguro("SELECT NOM_MODELO, NOM_REGLA, COD_RESULTADO, CNT_FILAS_FALLIDAS FROM {{CONTROL.CTL_CALIDAD}} "
                 "WHERE CLV_EJECUCION = %s ORDER BY COD_RESULTADO, NOM_MODELO", (clv,))
if calidad is not None:
    st.dataframe(calidad, hide_index=True, width="stretch")

with st.expander("Historial de corridas"):
    st.dataframe(resumen, hide_index=True, width="stretch")
