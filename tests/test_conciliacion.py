from calidad.conciliacion import Conciliacion, evaluar_tasa


def test_conciliacion_exacta_sin_doble_conteo_de_vacias():
    # 100 leídas: 6 rechazadas (incluye 1 vacía), 93 ganadoras, 1 duplicada descartada.
    c = Conciliacion(100, 6, 93, 1, 90, 2, 1)
    assert c.es_exacta and c.conciliadas == 100
    assert abs(c.tasa_rechazo - 0.06) < 1e-9


def test_conciliacion_inexacta():
    assert not Conciliacion(100, 6, 93, 0, 93, 0, 0).es_exacta
    assert not Conciliacion(100, 6, 93, 1, 90, 0, 0).es_exacta


def test_tasa():
    assert evaluar_tasa(0.10) == "PASS"
    assert evaluar_tasa(0.1001) == "FAIL"
    assert evaluar_tasa(None) == "WARN"
    assert Conciliacion(0, 0, 0, 0, 0, 0, 0).tasa_rechazo is None
