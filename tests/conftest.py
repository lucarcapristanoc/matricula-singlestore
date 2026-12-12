import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def _sin_dotenv_local(request, monkeypatch):
    """Las pruebas unitarias no leen el `.env` local: el resultado no depende de la máquina."""
    if request.node.get_closest_marker("integracion"):
        return
    import comun.config

    monkeypatch.setattr(comun.config, "_cargar_dotenv", lambda: None)
