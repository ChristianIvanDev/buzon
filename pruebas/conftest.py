"""Levanta un AWS simulado con Moto y le aplica la infraestructura real de `infra/` con OpenTofu."""

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest
from moto.server import ThreadedMotoServer

INFRA = Path(__file__).parent.parent / "infra"
FALSAS = {"AWS_ACCESS_KEY_ID": "prueba", "AWS_SECRET_ACCESS_KEY": "prueba", "AWS_DEFAULT_REGION": "us-east-1"}


@pytest.fixture(scope="session")
def nube(tmp_path_factory):
    tofu = shutil.which("tofu") or shutil.which("terraform")
    if not tofu:
        pytest.skip("falta OpenTofu")
    servidor = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    servidor.start()
    host, puerto = servidor.get_host_and_port()
    # Claves inventadas y todo dirigido al simulador: ni por error se llega a una cuenta de AWS.
    entorno = FALSAS | {"AWS_ENDPOINT_URL": f"http://{host}:{puerto}"}
    os.environ.pop("AWS_PROFILE", None)
    os.environ.update(entorno)
    # S3 Control antepone la cuenta al servidor (123456789012.127.0.0.1), un nombre que no existe. Go manda por el
    # proxy todo lo que no sea exactamente 127.0.0.1, así que ese proxy es el mismo simulador.
    para_tofu = os.environ | {"HTTP_PROXY": entorno["AWS_ENDPOINT_URL"], "NO_PROXY": "", "no_proxy": ""}

    estado = f"-state={tmp_path_factory.mktemp('estado') / 'tofu.tfstate'}"

    def correr(*orden):
        return subprocess.run(
            [tofu, *orden], cwd=INFRA, env=para_tofu, check=True, capture_output=True, text=True, encoding="utf-8", timeout=240
        ).stdout

    try:
        if not (INFRA / ".terraform").exists():
            correr("init", "-input=false")
        correr("apply", "-auto-approve", "-input=false", "-no-color", estado, "-var=simulador=true")
        salidas = {k: v["value"] for k, v in json.loads(correr("output", "-json", estado)).items()}
        cambios = correr("plan", "-input=false", "-no-color", estado, "-var=simulador=true")
        # Moto intenta atender la cola en contenedores. Aquí la atienden las pruebas, con el mismo código y sin competencia.
        funciones = boto3.client("lambda")
        for conexion in funciones.list_event_source_mappings()["EventSourceMappings"]:
            funciones.update_event_source_mapping(UUID=conexion["UUID"], Enabled=False)
        os.environ.update(CUBETA=salidas["cubeta"], TABLA=salidas["tabla"])
        yield SimpleNamespace(
            **salidas,
            cambios=cambios,
            s3=boto3.client("s3"),
            sqs=boto3.client("sqs"),
            dynamo=boto3.client("dynamodb"),
        )
    except subprocess.CalledProcessError as error:
        pytest.fail(error.stderr or error.stdout)
    finally:
        servidor.stop()


@pytest.fixture
def nombre():
    return uuid.uuid4().hex
