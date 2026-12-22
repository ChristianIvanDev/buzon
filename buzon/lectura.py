"""Decide qué es un documento y si se puede aceptar. Solo mira bytes: no conoce AWS ni la red."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from xml.parsers import expat

TAMANO_MAXIMO = 5 * 1024 * 1024
PROFUNDIDAD_MAXIMA = 64
CFDI = "http://www.sat.gob.mx/cfd/4"
TIMBRE = "http://www.sat.gob.mx/TimbreFiscalDigital"
LOCALES = "http://www.sat.gob.mx/implocal"

RFC = re.compile(r"[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}")
FOLIO = re.compile(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}")
FECHA = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
IMPORTE = re.compile(r"\d{1,18}(\.\d{1,6})?")
CENTAVO = Decimal("0.01")

MOTIVOS = {
    "vacio": "El archivo está vacío.",
    "muy_grande": "El archivo pasa de 5 MB.",
    "tipo_desconocido": "No es una factura XML ni un PDF.",
    "xml_roto": "El XML está mal formado o cortado.",
    "xml_peligroso": "El XML declara un DTD o entidades, algo que una factura nunca lleva.",
    "no_es_cfdi": "Es un XML, pero no una factura CFDI 4.0.",
    "falta_dato": "Falta un dato obligatorio de la factura.",
    "dato_invalido": "Un dato de la factura no tiene el formato debido.",
    "sin_timbre": "La factura no está timbrada: no trae folio fiscal.",
    "subtotal_no_cuadra": "La suma de los conceptos no da el subtotal.",
    "total_no_cuadra": "Subtotal, descuento e impuestos no dan el total.",
    "pdf_cortado": "El PDF está incompleto.",
    "folio_repetido": "Ya se aceptó otro archivo distinto con el mismo folio fiscal.",
}


class Rechazo(Exception):
    """El documento está mal y volver a intentarlo no lo arregla."""

    def __init__(self, codigo: str, detalle: str = "") -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.detalle = detalle


@dataclass(frozen=True)
class Documento:
    tipo: str  # "cfdi" o "pdf"
    extension: str
    datos: dict[str, str] = field(default_factory=dict)


@dataclass
class _Nodo:
    nombre: str
    atributos: dict[str, str]
    hijos: list[_Nodo] = field(default_factory=list)

    def hijo(self, nombre: str) -> _Nodo | None:
        return next((h for h in self.hijos if h.nombre == nombre), None)


def leer(contenido: bytes) -> Documento:
    """Devuelve el documento reconocido o lanza `Rechazo` con el motivo."""
    if not contenido:
        raise Rechazo("vacio")
    if len(contenido) > TAMANO_MAXIMO:
        raise Rechazo("muy_grande")
    if contenido.startswith(b"%PDF-"):
        if b"%%EOF" not in contenido[-1024:]:
            raise Rechazo("pdf_cortado")
        return Documento("pdf", "pdf")
    if contenido.removeprefix(b"\xef\xbb\xbf").lstrip()[:1] != b"<":
        raise Rechazo("tipo_desconocido")
    return Documento("cfdi", "xml", _factura(_arbol(contenido)))


def _arbol(contenido: bytes) -> _Nodo:
    """XML a nodos. Rechaza DTD y entidades antes de expandirlas (billion laughs, XXE)."""
    raiz = _Nodo("", {})
    pila = [raiz]

    def abre(nombre: str, atributos: dict[str, str]) -> None:
        if len(pila) > PROFUNDIDAD_MAXIMA:
            raise Rechazo("xml_peligroso", "demasiados niveles")
        nodo = _Nodo(nombre, atributos)
        pila[-1].hijos.append(nodo)
        pila.append(nodo)

    def cierra(_nombre: str) -> None:
        pila.pop()

    def prohibido(*_: object) -> None:
        raise Rechazo("xml_peligroso")

    lector = expat.ParserCreate(namespace_separator="|")
    lector.StartElementHandler = abre
    lector.EndElementHandler = cierra
    lector.StartDoctypeDeclHandler = prohibido
    lector.EntityDeclHandler = prohibido
    try:
        lector.Parse(contenido, True)
    except (expat.ExpatError, LookupError, ValueError) as error:
        raise Rechazo("xml_roto") from error
    return raiz.hijos[0]


def _factura(raiz: _Nodo) -> dict[str, str]:
    if raiz.nombre != f"{CFDI}|Comprobante" or raiz.atributos.get("Version") != "4.0":
        raise Rechazo("no_es_cfdi")
    emisor = raiz.hijo(f"{CFDI}|Emisor") or _Nodo("", {})
    receptor = raiz.hijo(f"{CFDI}|Receptor") or _Nodo("", {})
    tipo = _dato(raiz, "TipoDeComprobante", re.compile("[IETNP]"))
    datos = {
        "fecha": _dato(raiz, "Fecha", FECHA),
        "tipo_comprobante": tipo,
        "moneda": _dato(raiz, "Moneda", re.compile("[A-Z]{3}")),
        "total": _dato(raiz, "Total", IMPORTE),
        "rfc_emisor": _dato(emisor, "Rfc", RFC, "Emisor."),
        "rfc_receptor": _dato(receptor, "Rfc", RFC, "Receptor."),
        "folio_fiscal": _folio(raiz),
    }
    _cuadra(raiz)
    return datos


def _dato(nodo: _Nodo, nombre: str, formato: re.Pattern[str], prefijo: str = "") -> str:
    valor = nodo.atributos.get(nombre)
    if not valor:
        raise Rechazo("falta_dato", prefijo + nombre)
    if not formato.fullmatch(valor):
        raise Rechazo("dato_invalido", prefijo + nombre)
    return valor


def _folio(raiz: _Nodo) -> str:
    for complemento in (h for h in raiz.hijos if h.nombre == f"{CFDI}|Complemento"):
        timbre = complemento.hijo(f"{TIMBRE}|TimbreFiscalDigital")
        if timbre:
            folio = timbre.atributos.get("UUID", "").upper()
            if not FOLIO.fullmatch(folio):
                raise Rechazo("dato_invalido", "UUID")
            return folio
    raise Rechazo("sin_timbre")


def _numero(nodo: _Nodo | None, nombre: str) -> Decimal:
    """Importe opcional: si no viene, vale cero."""
    valor = nodo.atributos.get(nombre) if nodo else None
    if valor is None:
        return Decimal(0)
    if not IMPORTE.fullmatch(valor):
        raise Rechazo("dato_invalido", nombre)
    try:
        return Decimal(valor)
    except InvalidOperation as error:  # pragma: no cover - el patrón ya lo impide
        raise Rechazo("dato_invalido", nombre) from error


def _cuadra(raiz: _Nodo) -> None:
    _dato(raiz, "SubTotal", IMPORTE)
    subtotal = _numero(raiz, "SubTotal")
    conceptos = raiz.hijo(f"{CFDI}|Conceptos")
    if not conceptos or not conceptos.hijos:
        raise Rechazo("falta_dato", "Conceptos")
    # Cada concepto puede venir redondeado, así que se tolera un centavo por renglón.
    suma = sum((_numero(c, "Importe") for c in conceptos.hijos), Decimal(0))
    if abs(suma - subtotal) > CENTAVO * len(conceptos.hijos):
        raise Rechazo("subtotal_no_cuadra")

    impuestos = raiz.hijo(f"{CFDI}|Impuestos")
    total = subtotal - _numero(raiz, "Descuento")
    total += _numero(impuestos, "TotalImpuestosTrasladados") - _numero(impuestos, "TotalImpuestosRetenidos")
    for complemento in (h for h in raiz.hijos if h.nombre == f"{CFDI}|Complemento"):
        locales = complemento.hijo(f"{LOCALES}|ImpuestosLocales")
        total += _numero(locales, "TotaldeTraslados") - _numero(locales, "TotaldeRetenciones")
    if abs(total - _numero(raiz, "Total")) > CENTAVO:
        raise Rechazo("total_no_cuadra")
