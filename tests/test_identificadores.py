import pytest

from comun.identificadores import IdentificadorNoPermitido, ResolutorCapas, nombre_base
from comun.sanitizacion import sanitizar


def test_resuelve_capas_logicas():
    r = ResolutorCapas("matricula", "dev")
    assert nombre_base("MATRICULA", "PROD", "GOLD") == "MATRICULA_PROD_GOLD"
    assert r.renderizar("SELECT 1 FROM {{SILVER.ERR_MATRICULA}}") == (
        "SELECT 1 FROM `MATRICULA_DEV_SILVER`.`ERR_MATRICULA`"
    )
    assert r.tabla("GOLD", "FACT_MATRICULA_NVO") == "`MATRICULA_DEV_GOLD`.`FACT_MATRICULA_NVO`"


@pytest.mark.parametrize(
    ("capa", "tabla"),
    [("SILVER", "ERR_MATRICULA; DROP"), ("BRONZE", "ERR_MATRICULA"), ("OTRA", "X"), ("SILVER", "ERR_MATRICULA_NVO")],
)
def test_allowlist_rechaza(capa, tabla):
    with pytest.raises(IdentificadorNoPermitido):
        ResolutorCapas("MATRICULA", "DEV").tabla(capa, tabla)


@pytest.mark.parametrize("prefijo", ["MAT-RICULA", "1ABC", "A`B", ""])
def test_prefijo_invalido(prefijo):
    with pytest.raises(IdentificadorNoPermitido):
        ResolutorCapas(prefijo, "DEV")


def test_entorno_invalido():
    with pytest.raises(IdentificadorNoPermitido):
        ResolutorCapas("MATRICULA", "QA")


def test_plantilla_sin_resolver():
    with pytest.raises(IdentificadorNoPermitido):
        ResolutorCapas("MATRICULA", "DEV").renderizar("SELECT {{silver.x}}")


def test_sanitizacion():
    texto = sanitizar("fallo password=secreto123 dni 01234567 correo a.b@c.com")
    assert "secreto123" not in texto and "01234567" not in texto and "a.b@c.com" not in texto
    assert len(sanitizar("x" * 5000)) == 4000


def test_variables_vacias_usan_defecto(monkeypatch):
    """GitHub Actions exporta `${{ vars.X }}` inexistente como cadena vacía."""
    from comun.config import cargar_configuracion

    monkeypatch.setenv("SINGLESTORE_HOST", "svc-x.singlestore.com")
    monkeypatch.setenv("SINGLESTORE_USER", "u")
    monkeypatch.setenv("SINGLESTORE_PASSWORD", "p")
    for nombre in ("SINGLESTORE_DATABASE_PREFIX", "SINGLESTORE_PORT", "SINGLESTORE_SSL_MODE", "MATRICULA_ENTORNO"):
        monkeypatch.setenv(nombre, "")
    cfg = cargar_configuracion()
    assert (cfg.prefijo, cfg.puerto, cfg.modo_ssl, cfg.entorno) == ("MATRICULA", 3306, "VERIFY_IDENTITY", "DEV")


@pytest.mark.parametrize(("valor", "esperado"), [("", None), ("db_lucar_1", "db_lucar_1")])
def test_base_defecto(monkeypatch, valor, esperado):
    from comun.config import cargar_configuracion

    monkeypatch.setenv("SINGLESTORE_HOST", "svc-x.singlestore.com")
    monkeypatch.setenv("SINGLESTORE_USER", "u")
    monkeypatch.setenv("SINGLESTORE_PASSWORD", "p")
    monkeypatch.setenv("SINGLESTORE_DATABASE", valor)
    assert cargar_configuracion().base_defecto == esperado


def test_base_defecto_invalida(monkeypatch):
    from comun.config import ConfiguracionIncompleta, cargar_configuracion

    monkeypatch.setenv("SINGLESTORE_HOST", "svc-x.singlestore.com")
    monkeypatch.setenv("SINGLESTORE_USER", "u")
    monkeypatch.setenv("SINGLESTORE_PASSWORD", "p")
    monkeypatch.setenv("SINGLESTORE_DATABASE", "db`; DROP")
    with pytest.raises(ConfiguracionIncompleta):
        cargar_configuracion()


def test_base_unica_capas_como_prefijo():
    r = ResolutorCapas("MATRICULA", "DEV", "db_lucar_1")
    assert r.topologia == "BASE_UNICA"
    assert r.tabla("SILVER", "ERR_MATRICULA") == "`db_lucar_1`.`MATRICULA_DEV_SILVER__ERR_MATRICULA`"
    assert r.tabla("GOLD", "FACT_MATRICULA_NVO") == "`db_lucar_1`.`MATRICULA_DEV_GOLD__FACT_MATRICULA_NVO`"
    assert r.renderizar("SELECT 1 FROM {{CONTROL.CTL_EVENTO}}") == (
        "SELECT 1 FROM `db_lucar_1`.`MATRICULA_DEV_CONTROL__CTL_EVENTO`"
    )
    assert r.base("BRONZE") == "db_lucar_1"
    with pytest.raises(IdentificadorNoPermitido):
        r.tabla("BRONZE", "ERR_MATRICULA")


def test_base_unica_nombre_maximo_cabe_en_64():
    from comun.identificadores import TABLAS

    r = ResolutorCapas("A" * 20, "PROD", "db")
    for capa, tablas in TABLAS.items():
        for tabla in tablas:
            assert len(r.nombre_tabla(capa, tabla)) <= 64


@pytest.mark.parametrize("base", ["db`x", "db.x", "1 OR 1"])
def test_base_unica_invalida(base):
    with pytest.raises(IdentificadorNoPermitido):
        ResolutorCapas("MATRICULA", "DEV", base)


def test_topologia_base_unica_desde_config(monkeypatch):
    from comun.config import ConfiguracionIncompleta, cargar_configuracion

    monkeypatch.setenv("SINGLESTORE_HOST", "svc-x.singlestore.com")
    monkeypatch.setenv("SINGLESTORE_USER", "u")
    monkeypatch.setenv("SINGLESTORE_PASSWORD", "p")
    monkeypatch.setenv("MATRICULA_ENTORNO", "DEV")
    monkeypatch.setenv("SINGLESTORE_DATABASE_PREFIX", "MATRICULA")
    monkeypatch.setenv("MATRICULA_TOPOLOGIA", "BASE_UNICA")
    monkeypatch.setenv("SINGLESTORE_DATABASE", "db_lucar_1")
    assert cargar_configuracion().resolutor.base("GOLD") == "db_lucar_1"
    monkeypatch.setenv("MATRICULA_TOPOLOGIA", "BASES")
    assert cargar_configuracion().resolutor.base("GOLD") == "MATRICULA_DEV_GOLD"
    monkeypatch.setenv("MATRICULA_TOPOLOGIA", "BASE_UNICA")
    monkeypatch.setenv("SINGLESTORE_DATABASE", "")
    with pytest.raises(ConfiguracionIncompleta):
        cargar_configuracion()
    monkeypatch.setenv("MATRICULA_TOPOLOGIA", "OTRA")
    with pytest.raises(ConfiguracionIncompleta):
        cargar_configuracion()


def test_tls_desactivado_solo_en_local(monkeypatch):
    from comun.config import ConfiguracionIncompleta, cargar_configuracion

    monkeypatch.setenv("SINGLESTORE_USER", "u")
    monkeypatch.setenv("SINGLESTORE_PASSWORD", "p")
    monkeypatch.setenv("SINGLESTORE_SSL_MODE", "DESACTIVADO_LOCAL")
    monkeypatch.setenv("MATRICULA_ENTORNO", "DEV")
    monkeypatch.setenv("SINGLESTORE_HOST", "svc-x.singlestore.com")
    with pytest.raises(ConfiguracionIncompleta):
        cargar_configuracion()
    monkeypatch.setenv("SINGLESTORE_HOST", "127.0.0.1")
    assert cargar_configuracion().modo_ssl == "DESACTIVADO_LOCAL"
    monkeypatch.setenv("MATRICULA_ENTORNO", "PROD")
    with pytest.raises(ConfiguracionIncompleta):
        cargar_configuracion()
