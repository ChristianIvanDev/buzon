"""Lo que la página llama. Corre el flujo real sobre el simulador y cuenta cada paso que dio."""

from __future__ import annotations

import json
from dataclasses import asdict
from random import Random

from ejemplos import PDF, factura
from simulador import AlmacenMemoria, Cola, Corte, LibroMemoria, llegar

from buzon.flujo import ENTRADA, procesar
from buzon.lectura import MOTIVOS

BOMBA = '<!DOCTYPE x [<!ENTITY a "ja"><!ENTITY b "&a;&a;&a;&a;">]>'
MUESTRAS = {
    "buena": ("factura.xml", "Una factura correcta. Mándala dos veces: la segunda no se duplica.", factura()),
    "folio": ("factura-alterada.xml", "Otro contenido con el mismo folio fiscal.", factura(extra="alterada")),
    "total": ("total-mal.xml", "Subtotal más IVA no da el total.", factura(total="1610.00")),
    "cortada": ("a-medias.xml", "La descarga se cortó a la mitad.", factura()[:420]),
    "bomba": ("trampa.xml", "Trae entidades que crecen hasta tumbar al lector.", factura(antes=BOMBA)),
    "pdf": ("contrato.pdf", "Un documento que no es factura.", PDF),
}

PASOS = {
    "leer": "Lee el archivo",
    "copiar": "Lo copia a su lugar",
    "guardar": "Anota el resultado",
    "destino": "Consulta dónde quedó",
    "quitar": "Quita la copia sobrante",
    "borrar": "Borra el original",
}


class Observado:
    """Envuelve un puerto, anota sus llamadas y muere en la que se le pida."""

    def __init__(self, puerto: object, pasos: list[dict], muere_en: int, despues: bool) -> None:
        self._puerto, self._pasos, self._en, self._despues = puerto, pasos, muere_en, despues

    def __getattr__(self, nombre: str):
        funcion = getattr(self._puerto, nombre)

        def llamada(*args: object) -> object:
            paso = {"accion": nombre, "texto": PASOS[nombre], "fin": "bien"}
            self._pasos.append(paso)
            toca = len(self._pasos) == self._en
            if toca and not self._despues:
                paso["fin"] = "antes"
                raise Corte(nombre)
            try:
                return funcion(*args)
            except Exception as error:
                paso["fin"] = "ya estaba" if nombre == "guardar" else type(error).__name__
                raise
            finally:
                if toca:
                    paso["fin"] = "despues"
                    raise Corte(nombre)

        return llamada


def muestras() -> str:
    return json.dumps([{"clave": c, "nombre": n, "nota": nota} for c, (n, nota, _) in MUESTRAS.items()], ensure_ascii=False)


class Taller:
    def __init__(self) -> None:
        self.almacen, self.libro, self.cola = AlmacenMemoria(), LibroMemoria(), Cola()
        self.nombres: dict[str, str] = {}
        self.reloj = 0.0

    def enviar(self, nombre: str, contenido: bytes) -> str:
        entrada = f"{len(self.nombres) + 1:04}"
        self.nombres[entrada] = nombre
        llegar(self.almacen, self.cola, entrada, bytes(contenido))
        return entrada

    def enviar_muestra(self, clave: str) -> str:
        nombre, _, contenido = MUESTRAS[clave]
        return self.enviar(nombre, contenido)

    def atender(self, muere_en: int = 0, despues: bool = False) -> str:
        """Un intento. Si todo lo pendiente está escondido, adelanta el reloj hasta que reaparezca."""
        if self.cola.mensajes:
            self.reloj = max(self.reloj, min(m.visible for m in self.cola.mensajes))
        mensaje = self.cola.recibir(self.reloj)
        if not mensaje:
            return json.dumps(None)
        entrada, pasos = mensaje.llave.removeprefix(ENTRADA), []
        puertos = [Observado(p, pasos, muere_en, despues) for p in (self.almacen, self.libro)]
        try:
            procesar(mensaje.llave, mensaje.version, *puertos, lambda: "ahora")
            murio = False
            self.cola.terminar(mensaje)
        except Corte:
            murio = True
        return json.dumps(
            {"entrada": entrada, "nombre": self.nombres[entrada], "intento": mensaje.intentos, "pasos": pasos, "murio": murio},
            ensure_ascii=False,
        )

    def devolver(self) -> int:
        return self.cola.devolver()

    def estado(self) -> str:
        registros = [
            asdict(r) | {"nombre": self.nombres[r.entrada], "mensaje": MOTIVOS.get(r.motivo, "")} for r in self.libro.entradas.values()
        ]
        lugares = [llave.split("/")[0] for llave, _ in self.almacen.objetos]
        return json.dumps(
            {
                "registros": registros[::-1],
                "en_cola": [{"entrada": m.llave.removeprefix(ENTRADA), "intentos": m.intentos} for m in self.cola.mensajes],
                "en_revision": [m.llave.removeprefix(ENTRADA) for m in self.cola.revision],
                "archivos": {lugar: lugares.count(lugar) for lugar in ("entrada", "aceptados", "rechazados")},
            },
            ensure_ascii=False,
        )


def tormenta(cuantos: int, semilla: int) -> str:
    """Muchos archivos y un proceso que muere seguido. Al final se cuentan las piezas."""
    ejemplos = [MUESTRAS[c][2] for c in ("buena", "pdf", "total", "buena", "cortada")]
    azar, taller, muertes = Random(semilla), Taller(), 0  # noqa: S311 - no es para seguridad
    taller.cola.maximo = 1000  # aquí interesa que ninguno se pierda, no cuándo rendirse
    for i in range(cuantos):
        contenido = ejemplos[i % len(ejemplos)]
        if azar.random() < 0.7:  # la mayoría son distintos; el resto, repetidos
            contenido = contenido.replace(b"000000000001", b"%012d" % (i + 100))
        taller.enviar(f"archivo {i + 1}", contenido)
    while taller.cola.mensajes:
        muere = azar.randrange(1, 8) if azar.random() < 0.6 else 0
        muertes += json.loads(taller.atender(muere, azar.random() < 0.5))["murio"]
    estados = [r.estado for r in taller.libro.entradas.values()]
    return json.dumps(
        {
            "enviados": cuantos,
            "muertes": muertes,
            "aceptados": estados.count("aceptado"),
            "duplicados": estados.count("duplicado"),
            "rechazados": estados.count("rechazado"),
            "perdidos": cuantos - len(estados),
            "repetidos": estados.count("aceptado") - len(taller.libro.documentos),
            "huerfanos": sum(k.startswith("aceptados") for k, _ in taller.almacen.objetos) - len(taller.libro.documentos),
        }
    )
