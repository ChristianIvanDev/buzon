"""El recorrido de un documento, de la entrada a su lugar final.

Una cola puede entregar el mismo aviso dos veces y un proceso puede morir en cualquier línea. Por eso cada paso
se puede repetir sin efectos nuevos, y el orden importa: primero la copia, luego el registro y al final el borrado.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from buzon.lectura import TAMANO_MAXIMO, Rechazo, leer

ENTRADA = "entrada/"


@dataclass(frozen=True)
class Objeto:
    contenido: bytes
    version: str


@dataclass(frozen=True)
class Registro:
    """Lo que se guarda de cada archivo recibido. Nunca lleva nombres ni conceptos de la factura."""

    entrada: str
    version: str
    estado: str  # aceptado, rechazado o duplicado
    huella: str
    destino: str
    procesado: str
    tipo: str = ""
    motivo: str = ""
    detalle: str = ""
    datos: dict[str, str] = field(default_factory=dict)


class YaExiste(Exception):
    """Otro archivo ya ocupó lo que se quería guardar: `entrada`, `documento` o `folio`."""

    def __init__(self, que: str) -> None:
        super().__init__(que)
        self.que = que


class Almacen(Protocol):
    def leer(self, llave: str, version: str | None, maximo: int) -> Objeto | None: ...
    def copiar(self, llave: str, version: str, destino: str) -> None: ...
    def borrar(self, llave: str, version: str) -> None: ...
    def quitar(self, llave: str) -> None: ...


class Libro(Protocol):
    def guardar(self, registro: Registro) -> None:
        """Guarda todo o nada. Lanza `YaExiste` si algo ya estaba."""
        ...

    def destino(self, entrada: str, version: str) -> str:
        """Dónde quedó una entrada que ya se registró."""
        ...


def procesar(llave: str, version: str | None, almacen: Almacen, libro: Libro, ahora: Callable[[], str]) -> Registro | None:
    """Procesa un archivo. Devuelve None si un intento anterior ya lo había terminado."""
    objeto = almacen.leer(llave, version, TAMANO_MAXIMO + 1)
    if objeto is None:
        return None

    entrada = llave.removeprefix(ENTRADA)
    # De un archivo pasado de tamaño solo se leyó el principio: su huella no lo identificaría.
    huella = hashlib.sha256(objeto.contenido).hexdigest() if len(objeto.contenido) <= TAMANO_MAXIMO else ""
    base = {"entrada": entrada, "version": objeto.version, "huella": huella, "procesado": ahora()}

    def rechazado(motivo: str, detalle: str = "", **mas: object) -> Registro:
        return Registro(**base, estado="rechazado", destino=f"rechazados/{entrada}/{objeto.version}", motivo=motivo, detalle=detalle, **mas)

    try:
        documento = leer(objeto.contenido)
    except Rechazo as rechazo:
        registro = rechazado(rechazo.codigo, rechazo.detalle)
    else:
        destino = f"aceptados/{documento.tipo}/{huella}.{documento.extension}"
        registro = Registro(**base, estado="aceptado", destino=destino, tipo=documento.tipo, datos=documento.datos)

    almacen.copiar(llave, objeto.version, registro.destino)
    try:
        libro.guardar(registro)
    except YaExiste as error:
        if error.que == "entrada":
            # Otro intento ya terminó. Si lo mandó a otro lugar, la copia recién hecha sobra.
            if libro.destino(entrada, objeto.version) != registro.destino:
                almacen.quitar(registro.destino)
            registro = None
        elif error.que == "documento":
            registro = Registro(**base, estado="duplicado", destino=registro.destino, tipo=registro.tipo)
        else:
            # El folio ya es de otro archivo, así que esta copia nunca podrá aceptarse: se cambia de lugar.
            almacen.quitar(registro.destino)
            registro = rechazado("folio_repetido", tipo=registro.tipo)
            almacen.copiar(llave, objeto.version, registro.destino)
        if registro:
            try:
                libro.guardar(registro)
            except YaExiste:
                registro = None
    almacen.borrar(llave, objeto.version)
    return registro
