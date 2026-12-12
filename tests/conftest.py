import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PREFIJOS_CONFIGURACION = ("SINGLESTORE_", "MATRICULA_")


@pytest.fixture(autouse=True)
def _configuracion_aislada(request, monkeypatch):
    """Las pruebas unitarias no dependen de la máquina ni del job de CI.

    No leen el `.env` local y no heredan las variables SINGLESTORE_* / MATRICULA_* del entorno
    (el CD las define para todo el job, p. ej. MATRICULA_TOPOLOGIA=BASE_UNICA). Cada prueba fija
    con `monkeypatch.setenv` las que necesita. Las de integración usan la configuración real.
    """
    if request.node.get_closest_marker("integracion"):
        return
    import comun.config

    monkeypatch.setattr(comun.config, "_cargar_dotenv", lambda: None)
    for nombre in list(os.environ):
        if nombre.startswith(PREFIJOS_CONFIGURACION):
            monkeypatch.delenv(nombre)
