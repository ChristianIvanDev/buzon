"""S3, DynamoDB y SQS en memoria. Los usan la demostración del navegador y las pruebas de interrupciones."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import count

from buzon.flujo import ENTRADA, Objeto, Registro, YaExiste


class AlmacenMemoria:
    def __init__(self) -> None:
        self.objetos: dict[tuple[str, str], bytes] = {}
        self._versiones = count(1)

    def poner(self, llave: str, contenido: bytes) -> str:
        version = f"v{next(self._versiones)}"
        self.objetos[llave, version] = contenido
        return version

    def leer(self, llave: str, version: str | None, maximo: int) -> Objeto | None:
        version = version or next((v for k, v in reversed(self.objetos) if k == llave), "")
        contenido = self.objetos.get((llave, version))
        return None if contenido is None else Objeto(contenido[:maximo], version)

    def copiar(self, llave: str, version: str, destino: str) -> None:
        self.objetos[destino, "actual"] = self.objetos[llave, version]

    def borrar(self, llave: str, version: str) -> None:
        self.objetos.pop((llave, version), None)

    def quitar(self, llave: str) -> None:
        self.objetos.pop((llave, "actual"), None)


class LibroMemoria:
    def __init__(self) -> None:
        self.entradas: dict[tuple[str, str], Registro] = {}
        self.documentos: dict[str, Registro] = {}
        self.folios: dict[str, str] = {}

    def guardar(self, registro: Registro) -> None:
        folio = registro.datos.get("folio_fiscal")
        aceptado = registro.estado == "aceptado"
        if (registro.entrada, registro.version) in self.entradas:
            raise YaExiste("entrada")
        if aceptado and registro.huella in self.documentos:
            raise YaExiste("documento")
        if aceptado and folio in self.folios:
            raise YaExiste("folio")
        self.entradas[registro.entrada, registro.version] = registro
        if aceptado:
            self.documentos[registro.huella] = registro
            if folio:
                self.folios[folio] = registro.huella

    def destino(self, entrada: str, version: str) -> str:
        return self.entradas[entrada, version].destino


@dataclass
class Mensaje:
    llave: str
    version: str
    intentos: int = 0
    visible: float = 0


@dataclass
class Cola:
    """Como SQS: un mensaje recibido se esconde un rato y, si nadie lo borra, reaparece. Al agotar sus intentos se aparta."""

    maximo: int = 5
    espera: float = 180
    mensajes: list[Mensaje] = field(default_factory=list)
    revision: list[Mensaje] = field(default_factory=list)

    def recibir(self, ahora: float) -> Mensaje | None:
        for mensaje in [m for m in self.mensajes if m.visible <= ahora]:
            if mensaje.intentos >= self.maximo:
                self.mensajes.remove(mensaje)
                self.revision.append(mensaje)
                continue
            mensaje.intentos += 1
            mensaje.visible = ahora + self.espera
            return mensaje
        return None

    def terminar(self, mensaje: Mensaje) -> None:
        self.mensajes.remove(mensaje)

    def devolver(self) -> int:
        """Regresa a la cola lo apartado, después de arreglar la causa."""
        devueltos = [Mensaje(m.llave, m.version) for m in self.revision]
        self.mensajes += devueltos
        self.revision.clear()
        return len(devueltos)


def llegar(almacen: AlmacenMemoria, cola: Cola, entrada: str, contenido: bytes) -> None:
    llave = ENTRADA + entrada
    cola.mensajes.append(Mensaje(llave, almacen.poner(llave, contenido)))


class Corte(Exception):
    """El proceso murió a la mitad."""


class ConCortes:
    """Envuelve un puerto y muere en la llamada número `en`, antes o después de hacerla."""

    def __init__(self, puerto: object, cuenta: Callable[[], int], en: int, despues: bool) -> None:
        self._puerto, self._cuenta, self._en, self._despues = puerto, cuenta, en, despues

    def __getattr__(self, nombre: str) -> Callable[..., object]:
        funcion = getattr(self._puerto, nombre)

        def llamada(*args: object) -> object:
            toca = self._cuenta() == self._en
            if toca and not self._despues:
                raise Corte(nombre)
            try:
                return funcion(*args)
            finally:
                if toca:  # también si la llamada contestó con un error: el proceso muere sin llegar a verlo
                    raise Corte(nombre)

        return llamada
