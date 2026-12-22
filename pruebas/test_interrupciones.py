"""Mata el proceso en cada llamada posible, antes y después de hacerla, y lo vuelve a correr."""

from itertools import count

import pytest
from ejemplos import PDF, factura
from simulador import AlmacenMemoria, Cola, ConCortes, Corte, LibroMemoria, llegar

from buzon.flujo import procesar

CASOS = {
    "una factura": [factura()],
    "un pdf": [PDF],
    "un archivo malo": [b"basura"],
    "la misma factura dos veces": [factura(), factura()],
    "dos facturas con el mismo folio": [factura(), factura(extra="alterada")],
}


def correr(archivos, en=0, despues=False):
    almacen, libro, cola = AlmacenMemoria(), LibroMemoria(), Cola()
    for i, contenido in enumerate(archivos):
        llegar(almacen, cola, f"archivo-{i}", contenido)
    llamadas = count(1)
    puertos = [ConCortes(p, lambda: next(llamadas), en, despues) for p in (almacen, libro)]
    ahora, cortes = 0, 0
    while cola.mensajes:
        mensaje = cola.recibir(ahora)
        if not mensaje:
            ahora += cola.espera
            continue
        try:
            procesar(mensaje.llave, mensaje.version, *puertos, lambda: "hoy")
        except Corte:
            cortes += 1
            continue
        cola.terminar(mensaje)
    assert not cola.revision
    return almacen, libro, next(llamadas) - 1, cortes


def resumen(almacen, libro):
    """Lo que debe quedar igual con y sin cortes. Si uno falla, el otro puede llegar primero: importa el conjunto."""
    lugares = sorted(llave.split("/")[0] for llave, _ in almacen.objetos)
    return lugares, sorted(r.estado for r in libro.entradas.values()), len(libro.documentos), len(libro.folios)


@pytest.mark.parametrize("archivos", CASOS.values(), ids=CASOS.keys())
def test_ningun_corte_pierde_ni_duplica(archivos):
    almacen, libro, llamadas, _ = correr(archivos)
    esperado = resumen(almacen, libro)
    assert "entrada" not in esperado[0]
    assert len(esperado[1]) == len(archivos)
    for en in range(1, llamadas + 1):
        for despues in (False, True):
            almacen, libro, _, cortes = correr(archivos, en, despues)
            assert cortes == 1
            assert resumen(almacen, libro) == esperado, f"corte en la llamada {en}, {'después' if despues else 'antes'}"


def test_todo_registro_apunta_a_un_archivo_que_existe():
    for archivos in CASOS.values():
        almacen, libro, _, _ = correr(archivos)
        for registro in libro.entradas.values():
            assert (registro.destino, "actual") in almacen.objetos


def test_un_archivo_mas_grande_que_el_tope_se_aparta_sin_leerlo_entero():
    almacen, libro, _, _ = correr([b"<" + b"a" * (6 * 1024 * 1024)])
    [registro] = libro.entradas.values()
    assert (registro.estado, registro.motivo, registro.huella) == ("rechazado", "muy_grande", "")
