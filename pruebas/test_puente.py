import json

import pytest
from ejemplos import factura
from puente import Taller, tormenta


def test_muere_y_se_recupera():
    taller = Taller()
    taller.enviar("factura.xml", factura())
    primero = json.loads(taller.atender(3, True))
    assert (primero["murio"], primero["pasos"][-1]["fin"]) == (True, "despues")
    segundo = json.loads(taller.atender())
    assert (segundo["intento"], segundo["murio"]) == (2, False)
    estado = json.loads(taller.estado())
    assert [r["estado"] for r in estado["registros"]] == ["aceptado"]
    assert estado["archivos"] == {"entrada": 0, "aceptados": 1, "rechazados": 0}
    assert json.loads(taller.atender()) is None


def test_tras_cinco_fallos_se_aparta_y_se_puede_devolver():
    taller = Taller()
    taller.enviar("factura.xml", factura())
    for _ in range(5):
        assert json.loads(taller.atender(1))["murio"]
    assert json.loads(taller.atender()) is None
    assert json.loads(taller.estado())["en_revision"] == ["0001"]
    assert taller.devolver() == 1
    assert not json.loads(taller.atender())["murio"]


@pytest.mark.parametrize("semilla", range(20))
def test_tormenta(semilla):
    cuenta = json.loads(tormenta(60, semilla))
    assert cuenta["muertes"] > 10
    assert cuenta["perdidos"] == cuenta["repetidos"] == cuenta["huerfanos"] == 0
