import pytest
from ejemplos import FOLIO, PDF, factura

from buzon.lectura import MOTIVOS, TAMANO_MAXIMO, Rechazo, leer

LOCALES = (
    '<implocal:ImpuestosLocales xmlns:implocal="http://www.sat.gob.mx/implocal" version="1.0" '
    'TotaldeTraslados="30.00" TotaldeRetenciones="0.00"/>'
)
BOMBA = '<!DOCTYPE x [<!ENTITY a "ja"><!ENTITY b "&a;&a;&a;&a;">]>'


def test_acepta_una_factura_y_guarda_solo_lo_necesario():
    documento = leer(factura())
    assert documento.tipo == "cfdi"
    assert documento.datos == {
        "fecha": "2026-12-01T10:00:00",
        "tipo_comprobante": "I",
        "moneda": "MXN",
        "total": "1160.00",
        "rfc_emisor": "EKU9003173C9",
        "rfc_receptor": "XAXX010101000",
        "folio_fiscal": FOLIO,
    }


@pytest.mark.parametrize(
    "contenido",
    [
        PDF,
        b"\xef\xbb\xbf" + factura(),
        factura(folio=FOLIO.lower()),
        factura(descuento="100.00", iva="144.00", total="1044.00"),
        factura(retenido="100.00", total="1060.00"),
        factura(locales=LOCALES, total="1190.00"),
        factura(conceptos=("333.33", "333.33", "333.33")),
    ],
    ids=["pdf", "con BOM", "folio en minúsculas", "descuento", "retención", "impuesto local", "redondeo por renglón"],
)
def test_acepta(contenido):
    assert leer(contenido)


@pytest.mark.parametrize(
    ("contenido", "motivo", "detalle"),
    [
        (b"", "vacio", ""),
        (b"%PDF-" + b"0" * TAMANO_MAXIMO, "muy_grande", ""),
        (b"PK\x03\x04 un zip", "tipo_desconocido", ""),
        (PDF[:40], "pdf_cortado", ""),
        (factura()[:300], "xml_roto", ""),
        (b'<?xml version="1.0" encoding="inventada"?><a/>', "xml_roto", ""),
        (b"\xff<a/>", "tipo_desconocido", ""),
        (factura(antes=BOMBA), "xml_peligroso", ""),
        (b"<a>" * 100 + b"</a>" * 100, "xml_peligroso", "demasiados niveles"),
        (b"<html/>", "no_es_cfdi", ""),
        (factura(version="3.3"), "no_es_cfdi", ""),
        (factura(quitar='Rfc="XAXX010101000"'), "falta_dato", "Receptor.Rfc"),
        (factura(quitar='Moneda="MXN"'), "falta_dato", "Moneda"),
        (factura(conceptos=()), "falta_dato", "Conceptos"),
        (factura(emisor="123"), "dato_invalido", "Emisor.Rfc"),
        (factura(total="1e9"), "dato_invalido", "Total"),
        (factura(iva="-160"), "dato_invalido", "TotalImpuestosTrasladados"),
        (factura(folio="123"), "dato_invalido", "UUID"),
        (factura(folio=""), "sin_timbre", ""),
        (factura(conceptos=("900.00",)), "subtotal_no_cuadra", ""),
        (factura(total="1160.02"), "total_no_cuadra", ""),
    ],
)
def test_rechaza_con_su_motivo(contenido, motivo, detalle):
    with pytest.raises(Rechazo) as error:
        leer(contenido)
    assert (error.value.codigo, error.value.detalle) == (motivo, detalle)
    assert motivo in MOTIVOS


def test_cualquier_corte_del_archivo_se_rechaza_sin_reventar():
    completa = factura()
    for largo in range(len(completa) - 1):
        with pytest.raises(Rechazo):
            leer(completa[:largo])
