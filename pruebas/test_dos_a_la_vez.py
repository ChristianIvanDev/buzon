"""Dos procesos al mismo tiempo, en todos los órdenes posibles y no solo en los que toquen por suerte."""

from itertools import combinations
from threading import Semaphore, Thread

import pytest
from ejemplos import factura
from simulador import AlmacenMemoria, Cola, LibroMemoria, llegar
from test_interrupciones import resumen

from buzon.flujo import procesar

PASOS = 7  # lo más que llama un proceso a sus puertos: leer, copiar, guardar, quitar, copiar, guardar y borrar


class PorTurnos:
    """Un proceso que se detiene antes de cada llamada hasta que le toca."""

    def __init__(self, puertos, mensaje):
        self.sigue, self.listo, self.vivo, self.fallo = Semaphore(0), Semaphore(0), True, None
        self.hilo = Thread(target=self._correr, args=(puertos, mensaje), daemon=True)
        self.hilo.start()
        self.listo.acquire()

    def _correr(self, puertos, mensaje):
        try:
            procesar(mensaje.llave, mensaje.version, *(self._envuelto(p) for p in puertos), lambda: "hoy")
        except KeyError as error:  # el otro ya se llevó el archivo: S3 contestaría NoSuchVersion
            self.fallo = error
        self.vivo = False
        self.listo.release()

    def _envuelto(self, puerto):
        turnos = self

        class Envuelto:
            def __getattr__(self, nombre):
                def llamada(*args):
                    turnos.listo.release()
                    turnos.sigue.acquire()
                    return getattr(puerto, nombre)(*args)

                return llamada

        return Envuelto()

    def paso(self):
        if self.vivo:
            self.sigue.release()
            self.listo.acquire()


ESCENARIOS = {
    "el mismo aviso entregado dos veces": ([factura()], [0, 0]),
    "la misma factura en dos archivos": ([factura(), factura()], [0, 1]),
    "dos facturas con el mismo folio": ([factura(), factura(extra="alterada")], [0, 1]),
    "aviso doble de un folio ya usado": ([factura(), factura(extra="alterada")], [1, 1]),
}


@pytest.mark.parametrize(("archivos", "quienes"), ESCENARIOS.values(), ids=ESCENARIOS.keys())
def test_en_cualquier_orden_queda_lo_mismo(archivos, quienes):
    resultados = set()
    for turnos_de_a in combinations(range(2 * PASOS), PASOS):
        almacen, libro, cola = AlmacenMemoria(), LibroMemoria(), Cola()
        for i, contenido in enumerate(archivos):
            llegar(almacen, cola, f"archivo-{i}", contenido)
        avisos = list(cola.mensajes)
        for i, aviso in enumerate(avisos):
            if i not in quienes:
                procesar(aviso.llave, aviso.version, almacen, libro, lambda: "hoy")

        a, b = (PorTurnos((almacen, libro), avisos[i]) for i in quienes)
        for turno in range(2 * PASOS):
            (a if turno in turnos_de_a else b).paso()
        assert not a.vivo and not b.vivo

        for proceso, i in zip((a, b), quienes, strict=True):
            if proceso.fallo:  # vuelve a la cola y se intenta otra vez
                procesar(avisos[i].llave, avisos[i].version, almacen, libro, lambda: "hoy")
        lugares, estados, documentos, folios = resumen(almacen, libro)
        resultados.add((tuple(lugares), tuple(estados), documentos, folios))
    assert len(resultados) == 1, resultados
    [(lugares, estados, documentos, _)] = resultados
    assert "entrada" not in lugares
    assert len(estados) == len(archivos)
    assert documentos == 1
