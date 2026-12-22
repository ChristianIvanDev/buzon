"""Función Lambda de la API: da permiso para subir un archivo y dice en qué quedó."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import uuid
from functools import cache
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer
from botocore.config import Config

from buzon.flujo import ENTRADA
from buzon.lectura import MOTIVOS, RFC, TAMANO_MAXIMO

MINUTOS_PARA_SUBIR = 10
POR_PAGINA = 50
IDENTIFICADOR = re.compile(r"[0-9a-f]{32}")
OCULTOS = {"pk", "sk", "emisor_pk", "emisor_sk", "destino", "huella"}
AJUSTES = Config(signature_version="s3v4", connect_timeout=2, read_timeout=5)


class Falla(Exception):
    def __init__(self, estado: int, codigo: str, mensaje: str) -> None:
        super().__init__(codigo)
        self.estado, self.codigo, self.mensaje = estado, codigo, mensaje


@cache
def clientes() -> tuple[Any, Any]:
    return boto3.client("s3", config=AJUSTES), boto3.client("dynamodb", config=Config(connect_timeout=2, read_timeout=5))


def manejar(evento: dict[str, Any], _contexto: object) -> dict[str, Any]:
    rutas = {"POST /entradas": pedir_entrada, "GET /entradas/{id}": ver_entrada, "GET /facturas": listar_facturas}
    try:
        ruta = rutas.get(evento.get("routeKey", ""))
        if not ruta:
            raise Falla(404, "no_existe", "Esa ruta no existe.")
        estado, cuerpo = ruta(evento)
    except Falla as falla:
        estado, cuerpo = falla.estado, {"codigo": falla.codigo, "mensaje": falla.mensaje}
    return {
        "statusCode": estado,
        "headers": {"content-type": "application/json; charset=utf-8", "cache-control": "no-store"},
        "body": json.dumps(cuerpo, ensure_ascii=False),
    }


def pedir_entrada(_evento: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """El archivo va directo a S3. El permiso sirve para un solo nombre, con tope de tamaño y diez minutos de vida."""
    identificador = uuid.uuid4().hex
    permiso = clientes()[0].generate_presigned_post(
        os.environ["CUBETA"],
        ENTRADA + identificador,
        Conditions=[["content-length-range", 1, TAMANO_MAXIMO]],
        ExpiresIn=MINUTOS_PARA_SUBIR * 60,
    )
    return 201, {"id": identificador, "subir": permiso}


def ver_entrada(evento: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    identificador = (evento.get("pathParameters") or {}).get("id", "")
    if not IDENTIFICADOR.fullmatch(identificador):
        raise Falla(400, "id_invalido", "El identificador no tiene el formato debido.")
    filas = _consultar(KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": {"S": f"ENTRADA#{identificador}"}})[0]
    if not filas:
        raise Falla(404, "sin_procesar", "Todavía no se procesa, o no existe.")
    ultima = max(filas, key=lambda fila: fila["procesado"])
    if motivo := ultima.get("motivo"):
        ultima["mensaje"] = MOTIVOS[motivo]
    return 200, {"id": identificador, **_publico(ultima)}


def listar_facturas(evento: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    consulta = evento.get("queryStringParameters") or {}
    emisor = consulta.get("emisor", "").upper()
    if not RFC.fullmatch(emisor):
        raise Falla(400, "rfc_invalido", "Falta el RFC del emisor o no tiene el formato debido.")
    pagina = {"ExclusiveStartKey": _abrir(consulta["siguiente"], emisor)} if consulta.get("siguiente") else {}
    filas, sigue = _consultar(
        IndexName="por_emisor",
        KeyConditionExpression="emisor_pk = :rfc",
        ExpressionAttributeValues={":rfc": {"S": f"RFC#{emisor}"}},
        ScanIndexForward=False,
        Limit=POR_PAGINA,
        **pagina,
    )
    return 200, {"facturas": [_publico(f) for f in filas], "siguiente": _cerrar(sigue)}


def _consultar(**consulta: Any) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    respuesta = clientes()[1].query(TableName=os.environ["TABLA"], **consulta)
    leer = TypeDeserializer().deserialize
    return [{k: leer(v) for k, v in fila.items()} for fila in respuesta["Items"]], respuesta.get("LastEvaluatedKey")


def _publico(fila: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in fila.items() if k not in OCULTOS}


def _cerrar(llave: dict[str, Any] | None) -> str | None:
    """La posición de la página siguiente, en un texto que se puede poner en la dirección."""
    if not llave:
        return None
    partes = "|".join([llave["pk"]["S"], llave["emisor_sk"]["S"]])
    return base64.urlsafe_b64encode(partes.encode()).decode()


def _abrir(texto: str, emisor: str) -> dict[str, Any]:
    try:
        pk, orden = base64.urlsafe_b64decode(texto).decode().split("|")
    except (binascii.Error, ValueError) as error:
        raise Falla(400, "pagina_invalida", "La página pedida no es válida.") from error
    return {"pk": {"S": pk}, "sk": {"S": "DOC"}, "emisor_pk": {"S": f"RFC#{emisor}"}, "emisor_sk": {"S": orden}}
