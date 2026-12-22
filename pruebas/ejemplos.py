"""Facturas ficticias. Los RFC son los genéricos y de prueba del SAT; ningún dato es de una persona real."""

FOLIO = "A1B2C3D4-0000-4000-8000-000000000001"


def factura(
    *,
    version="4.0",
    folio=FOLIO,
    subtotal="1000.00",
    descuento="",
    iva="160.00",
    retenido="",
    total="1160.00",
    emisor="EKU9003173C9",
    conceptos=("1000.00",),
    locales="",
    antes="",
    quitar="",
    extra="",
) -> bytes:
    atributos = f'Fecha="2026-12-01T10:00:00" TipoDeComprobante="I" Moneda="MXN" SubTotal="{subtotal}" Total="{total}"'
    atributos += f' Descuento="{descuento}"' if descuento else ""
    retencion = f' TotalImpuestosRetenidos="{retenido}"' if retenido else ""
    renglones = "".join(f'<cfdi:Concepto Descripcion="Servicio {extra}" Importe="{c}"/>' for c in conceptos)
    timbre = f'<tfd:TimbreFiscalDigital xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" UUID="{folio}"/>' if folio else ""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>{antes}
<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="{version}" {atributos}>
  <cfdi:Emisor Rfc="{emisor}" Nombre="EMPRESA DE PRUEBA" RegimenFiscal="601"/>
  <cfdi:Receptor Rfc="XAXX010101000" Nombre="PUBLICO EN GENERAL" UsoCFDI="S01"/>
  <cfdi:Conceptos>{renglones}</cfdi:Conceptos>
  <cfdi:Impuestos TotalImpuestosTrasladados="{iva}"{retencion}/>
  <cfdi:Complemento>{timbre}{locales}</cfdi:Complemento>
</cfdi:Comprobante>"""
    return xml.replace(quitar, "").encode()


PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
