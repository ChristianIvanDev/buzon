"""Los dos puertos del flujo sobre S3 y DynamoDB. boto3 ya viene en el entorno de Lambda."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from buzon.flujo import Objeto, Registro, YaExiste

AUSENTE = {"NoSuchKey", "NoSuchVersion", "404"}


class AlmacenS3:
    def __init__(self, s3: Any, cubeta: str) -> None:
        self.s3 = s3
        self.cubeta = cubeta

    def leer(self, llave: str, version: str | None, maximo: int) -> Objeto | None:
        cual = {"VersionId": version} if version else {}
        try:
            respuesta = self.s3.get_object(Bucket=self.cubeta, Key=llave, **cual)
        except ClientError as error:
            if error.response["Error"]["Code"] in AUSENTE:
                return None
            raise
        # Se borra y se copia exactamente la versión leída, aunque mientras tanto suban otra con el mismo nombre.
        with respuesta["Body"] as cuerpo:
            return Objeto(cuerpo.read(maximo), respuesta["VersionId"])

    def copiar(self, llave: str, version: str, destino: str) -> None:
        origen = {"Bucket": self.cubeta, "Key": llave, "VersionId": version}
        self.s3.copy_object(Bucket=self.cubeta, Key=destino, CopySource=origen)

    def borrar(self, llave: str, version: str) -> None:
        self.s3.delete_object(Bucket=self.cubeta, Key=llave, VersionId=version)

    def quitar(self, llave: str) -> None:
        self.s3.delete_object(Bucket=self.cubeta, Key=llave)


class LibroDynamo:
    """Una sola tabla. Cada archivo recibido, cada documento y cada folio fiscal tienen su propia fila."""

    def __init__(self, dynamo: Any, tabla: str) -> None:
        self.dynamo = dynamo
        self.tabla = tabla

    def guardar(self, registro: Registro) -> None:
        filas = [("entrada", fila_entrada(registro))]
        if registro.estado == "aceptado":
            filas.append(("documento", fila_documento(registro)))
            if folio := registro.datos.get("folio_fiscal"):
                filas.append(("folio", {"pk": f"FOLIO#{folio}", "sk": "FOLIO", "huella": registro.huella}))
        try:
            self.dynamo.transact_write_items(TransactItems=[self._nueva(fila) for _, fila in filas])
        except self.dynamo.exceptions.TransactionCanceledException as error:
            razones = [r.get("Code") for r in error.response.get("CancellationReasons", [])]
            for (que, _), razon in zip(filas, razones, strict=False):
                if razon == "ConditionalCheckFailed":
                    raise YaExiste(que) from error
            raise

    def destino(self, entrada: str, version: str) -> str:
        llave = {"pk": {"S": f"ENTRADA#{entrada}"}, "sk": {"S": version}}
        respuesta = self.dynamo.get_item(TableName=self.tabla, Key=llave, ConsistentRead=True, ProjectionExpression="destino")
        return respuesta["Item"]["destino"]["S"]

    def _nueva(self, fila: dict[str, str]) -> dict[str, Any]:
        item = {nombre: {"S": valor} for nombre, valor in fila.items() if valor}
        return {"Put": {"TableName": self.tabla, "Item": item, "ConditionExpression": "attribute_not_exists(pk)"}}


def fila_entrada(r: Registro) -> dict[str, str]:
    return {
        "pk": f"ENTRADA#{r.entrada}",
        "sk": r.version,
        "estado": r.estado,
        "tipo": r.tipo,
        "motivo": r.motivo,
        "detalle": r.detalle,
        "huella": r.huella,
        "destino": r.destino,
        "procesado": r.procesado,
    }


def fila_documento(r: Registro) -> dict[str, str]:
    fila = {"pk": f"DOC#{r.huella}", "sk": "DOC", "tipo": r.tipo, "destino": r.destino, "procesado": r.procesado, **r.datos}
    if emisor := r.datos.get("rfc_emisor"):
        fila |= {"emisor_pk": f"RFC#{emisor}", "emisor_sk": f"{r.datos['fecha']}#{r.huella}"}
    return fila
