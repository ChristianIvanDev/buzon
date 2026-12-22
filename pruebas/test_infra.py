import re

import pytest

pytestmark = pytest.mark.xdist_group("nube")

# Moto no guarda las etiquetas de la cubeta y devuelve el JSON de la cola con otros espacios. La política depende de ella.
CULPA_DE_MOTO = {"aws_s3_bucket.documentos", "aws_sqs_queue.entrada", "aws_sqs_queue_policy.entrada"}


def test_aplicarla_otra_vez_no_crea_ni_destruye_nada(nube):
    cambiados = set(re.findall(r"# (\S+) (?:will|must) be (?!read)", nube.cambios))
    assert cambiados <= CULPA_DE_MOTO, nube.cambios
    assert "No changes" in nube.cambios or "0 to add" in nube.cambios and "0 to destroy" in nube.cambios
