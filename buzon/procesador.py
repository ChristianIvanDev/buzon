"""Función Lambda que atiende la cola."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from functools import cache
from typing import Any
from urllib.parse import unquote_plus

import boto3
from botocore.config import Config

from buzon.aws import AlmacenS3, LibroDynamo
from buzon.flujo import procesar

bitacora = logging.getLogger("buzon")
bitacora.setLevel(logging.INFO)

# La función entera tiene 30 s: un servicio lento debe fallar antes, para que la cola lo vuelva a intentar.
AJUSTES = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 3, "mode": "standard"})


@cache
def puertos() -> tuple[AlmacenS3, LibroDynamo]:
    return (
        AlmacenS3(boto3.client("s3", config=AJUSTES), os.environ["CUBETA"]),
        LibroDynamo(boto3.client("dynamodb", config=AJUSTES), os.environ["TABLA"]),
    )


def manejar(evento: dict[str, Any], _contexto: object) -> dict[str, Any]:
    """Devuelve solo los mensajes que fallaron: los demás del lote no se repiten."""
    fallidos = []
    for mensaje in evento["Records"]:
        try:
            _atender(json.loads(mensaje["body"]))
        except Exception as error:  # cualquier falla debe volver a la cola, no perderse
            _anotar("falla", mensaje=mensaje["messageId"], error=type(error).__name__)
            fallidos.append({"itemIdentifier": mensaje["messageId"]})
    return {"batchItemFailures": fallidos}


def _atender(aviso: dict[str, Any]) -> None:
    if aviso.get("Event") == "s3:TestEvent":  # S3 lo manda una vez, al conectar la cola
        return
    almacen, libro = puertos()
    for suceso in aviso["Records"]:
        objeto = suceso["s3"]["object"]
        registro = procesar(unquote_plus(objeto["key"]), objeto.get("versionId"), almacen, libro, _ahora)
        if registro:
            _anotar("documento", estado=registro.estado, tipo=registro.tipo, motivo=registro.motivo, huella=registro.huella[:12])
        else:
            _anotar("repetido")


def _ahora() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _anotar(suceso: str, **datos: str) -> None:
    """Bitácora en JSON, sin RFC, importes ni nombres de archivo."""
    bitacora.info(json.dumps({"suceso": suceso, **datos}, ensure_ascii=False))
