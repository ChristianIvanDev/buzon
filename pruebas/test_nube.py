"""El recorrido completo sobre la infraestructura aplicada: subir, avisar, procesar y consultar."""

import base64
import json
import logging

import boto3
import pytest
import requests
from ejemplos import PDF, factura
from moto.iam.access_control import IAMPolicy, PermissionResult

from buzon import api, procesador

pytestmark = pytest.mark.xdist_group("nube")


def pedir(ruta, **evento):
    respuesta = api.manejar({"routeKey": ruta, **evento}, None)
    return respuesta["statusCode"], json.loads(respuesta["body"])


def subir(contenido):
    estado, permiso = pedir("POST /entradas")
    assert estado == 201
    subida = requests.post(permiso["subir"]["url"], data=permiso["subir"]["fields"], files={"file": contenido}, timeout=10)
    return permiso["id"], subida


def atender(nube):
    """Lo que hace Lambda con la cola: entrega un lote y borra solo lo que no falló."""
    mensajes = nube.sqs.receive_message(QueueUrl=nube.cola, MaxNumberOfMessages=10).get("Messages", [])
    if not mensajes:
        return 0, []
    lote = {"Records": [{"messageId": m["MessageId"], "body": m["Body"]} for m in mensajes]}
    fallidos = [f["itemIdentifier"] for f in procesador.manejar(lote, None)["batchItemFailures"]]
    for mensaje in mensajes:
        if mensaje["MessageId"] in fallidos:
            nube.sqs.change_message_visibility(QueueUrl=nube.cola, ReceiptHandle=mensaje["ReceiptHandle"], VisibilityTimeout=0)
        else:
            nube.sqs.delete_message(QueueUrl=nube.cola, ReceiptHandle=mensaje["ReceiptHandle"])
    return len(mensajes), fallidos


def vaciar(nube):
    while atender(nube)[0]:
        pass


def llaves(nube, prefijo):
    return [o["Key"] for o in nube.s3.list_objects_v2(Bucket=nube.cubeta, Prefix=prefijo).get("Contents", [])]


def test_de_la_subida_a_la_consulta(nube):
    folio = "00000000-0000-4000-8000-000000000010"
    identificador, subida = subir(factura(folio=folio, emisor="AAA010101AAA"))
    assert subida.status_code == 204
    assert pedir("GET /entradas/{id}", pathParameters={"id": identificador})[0] == 404
    vaciar(nube)

    estado, cuerpo = pedir("GET /entradas/{id}", pathParameters={"id": identificador})
    assert (estado, cuerpo["estado"], cuerpo["tipo"]) == (200, "aceptado", "cfdi")
    estado, cuerpo = pedir("GET /facturas", queryStringParameters={"emisor": "aaa010101aaa"})
    assert [f["folio_fiscal"] for f in cuerpo["facturas"]] == [folio]
    assert not {"pk", "sk", "huella", "destino"} & set(cuerpo["facturas"][0])
    assert llaves(nube, "entrada/") == []


def test_repetida_y_folio_ajeno(nube):
    folio = "00000000-0000-4000-8000-000000000020"
    ids = []
    for contenido in (factura(folio=folio), factura(folio=folio), factura(folio=folio, extra="alterada")):
        ids.append(subir(contenido)[0])
        vaciar(nube)
    vistas = [pedir("GET /entradas/{id}", pathParameters={"id": i})[1] for i in ids]
    assert [v["estado"] for v in vistas] == ["aceptado", "duplicado", "rechazado"]
    assert vistas[2]["motivo"] == "folio_repetido"
    assert vistas[2]["mensaje"]


def test_el_permiso_firma_el_nombre_y_el_tope(nube):
    _, permiso = pedir("POST /entradas")
    campos = permiso["subir"]["fields"]
    # Moto no aplica esta política, así que se revisa que vaya firmada. El procesador lo vuelve a comprobar por su cuenta.
    politica = json.loads(base64.b64decode(campos["policy"]))["conditions"]
    assert ["content-length-range", 1, 5 * 1024 * 1024] in politica
    assert {"key": f"entrada/{permiso['id']}"} in politica


def test_un_fallo_no_arrastra_al_resto_del_lote_y_acaba_en_revision(nube, monkeypatch):
    malo, bueno = subir(b"%PDF-malo%%EOF")[0], subir(PDF)[0]
    original = procesador.procesar

    def con_falla(llave, *resto):
        if llave.endswith(malo):
            raise ConnectionError("DynamoDB no contesta")
        return original(llave, *resto)

    monkeypatch.setattr(procesador, "procesar", con_falla)
    for _ in range(12):
        atender(nube)
    assert pedir("GET /entradas/{id}", pathParameters={"id": bueno})[1]["estado"] == "aceptado"
    apartados = nube.sqs.receive_message(QueueUrl=nube.revision, VisibilityTimeout=0)["Messages"]
    assert [malo in m["Body"] for m in apartados] == [True]

    monkeypatch.undo()  # se arregló la causa: el mismo mensaje se vuelve a procesar sin pedirle nada al cliente
    procesador.manejar({"Records": [{"messageId": "1", "body": apartados[0]["Body"]}]}, None)
    assert pedir("GET /entradas/{id}", pathParameters={"id": malo})[1]["estado"] == "aceptado"


def test_paginas(nube, monkeypatch):
    monkeypatch.setattr(api, "POR_PAGINA", 2)
    folios = {f"00000000-0000-4000-8000-0000000003{i:02}" for i in range(5)}
    for folio in folios:
        subir(factura(folio=folio, emisor="BBB010101BBB"))
    vaciar(nube)
    vistos, siguiente = [], ""
    while siguiente is not None:
        _, pagina = pedir("GET /facturas", queryStringParameters={"emisor": "BBB010101BBB", "siguiente": siguiente})
        vistos += [f["folio_fiscal"] for f in pagina["facturas"]]
        siguiente = pagina["siguiente"]
    assert len(vistos) == 5
    assert set(vistos) == folios


@pytest.mark.parametrize(
    ("ruta", "evento", "estado", "codigo"),
    [
        ("GET /entradas/{id}", {"pathParameters": {"id": "../x"}}, 400, "id_invalido"),
        ("GET /entradas/{id}", {"pathParameters": {"id": "0" * 32}}, 404, "sin_procesar"),
        ("GET /facturas", {}, 400, "rfc_invalido"),
        ("GET /facturas", {"queryStringParameters": {"emisor": "AAA010101AAA", "siguiente": "%%%"}}, 400, "pagina_invalida"),
        ("DELETE /facturas", {}, 404, "no_existe"),
    ],
)
def test_errores_de_la_api(nube, ruta, evento, estado, codigo):
    respuesta = pedir(ruta, **evento)
    assert (respuesta[0], respuesta[1]["codigo"]) == (estado, codigo)


def test_la_bitacora_no_lleva_datos_de_la_factura(nube, caplog):
    caplog.set_level(logging.INFO)
    folio = "00000000-0000-4000-8000-000000000040"
    identificador, _ = subir(factura(folio=folio))
    vaciar(nube)
    lineas = [r.getMessage() for r in caplog.records if r.name == "buzon"]
    assert any('"aceptado"' in linea for linea in lineas)
    for dato in ("EKU9003173C9", "XAXX010101000", "1160.00", folio, identificador):
        assert not any(dato in linea for linea in lineas)


ACCIONES = {
    "GetObject": "s3:GetObjectVersion",
    "CopyObject": "s3:PutObject",
    "TransactWriteItems": "dynamodb:PutItem",
    "GetItem": "dynamodb:GetItem",
    "Query": "dynamodb:Query",
}


def usos(operacion, p, tabla):
    """Qué permisos pide AWS por una llamada: pares de acción y recurso."""
    if operacion == "CreateBucket":  # botocore lo simula para armar la dirección del permiso firmado; no lo llama
        return
    if operacion == "DeleteObject":
        accion = "s3:DeleteObjectVersion" if "VersionId" in p else "s3:DeleteObject"
    else:
        accion = ACCIONES[operacion]
    if "Bucket" in p:
        yield accion, f"arn:aws:s3:::{p['Bucket']}/{p['Key']}"
        if origen := p.get("CopySource"):
            yield "s3:GetObjectVersion", f"arn:aws:s3:::{origen['Bucket']}/{origen['Key']}"
    else:
        yield accion, tabla + (f"/index/{p['IndexName']}" if "IndexName" in p else "")


def test_cada_funcion_tiene_justo_los_permisos_que_usa(nube, monkeypatch):
    """Moto no revisa permisos por recurso, así que se anota cada llamada y se evalúa con la política aplicada."""
    tabla = nube.dynamo.describe_table(TableName=nube.tabla)["Table"]["TableArn"]
    iam = boto3.client("iam")
    llamadas = {"procesador": set(), "api": set()}

    def anotar(funcion):
        def oyente(params, model, **_):
            llamadas[funcion].update(usos(model.name, dict(params), tabla))

        return oyente

    procesador.puertos.cache_clear()
    api.clientes.cache_clear()
    almacen, libro = procesador.puertos()
    for funcion, clientes in {"procesador": (almacen.s3, libro.dynamo), "api": api.clientes()}.items():
        for cliente in clientes:
            cliente.meta.events.register("provide-client-params.*.*", anotar(funcion))

    folio = "00000000-0000-4000-8000-000000000050"
    for contenido in (factura(folio=folio), factura(folio=folio, extra="alterada"), b"basura"):
        subir(contenido)
    vaciar(nube)
    libro.destino(*next((r["pk"]["S"][8:], r["sk"]["S"]) for r in filas_de_entrada(nube)))
    pedir("GET /facturas", queryStringParameters={"emisor": "EKU9003173C9"})
    llamadas["api"].add(("s3:PutObject", f"arn:aws:s3:::{nube.cubeta}/entrada/x"))  # lo ejerce el permiso firmado

    no_visibles = {"s3:ListBucket", "s3:GetObject"} | {"logs:CreateLogStream", "logs:PutLogEvents"}
    for funcion, usadas in llamadas.items():
        documento = iam.get_role_policy(RoleName=f"buzon-{funcion}", PolicyName="permisos")["PolicyDocument"]
        politica = IAMPolicy(json.dumps(documento))
        for accion, recurso in usadas:
            assert politica.is_action_permitted(accion, recurso) == PermissionResult.PERMITTED, (funcion, accion, recurso)
        concedidas = {a for s in documento["Statement"] for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])}
        de_mas = {a for a in concedidas if not a.startswith("sqs:")} - {a for a, _ in usadas} - no_visibles
        assert not de_mas, (funcion, de_mas)
        ajeno = politica.is_action_permitted("s3:PutObject", f"arn:aws:s3:::{nube.cubeta}/otra/x")
        assert ajeno == PermissionResult.NEUTRAL


def filas_de_entrada(nube):
    return [i for i in nube.dynamo.scan(TableName=nube.tabla)["Items"] if i["pk"]["S"].startswith("ENTRADA#")]
