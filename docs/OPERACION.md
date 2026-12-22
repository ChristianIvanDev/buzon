# Operación

## Sonó `buzon-mensajes-por-revisar`

Un mensaje falló cinco veces. El archivo sigue en `entrada/`; nada se perdió. Un documento mal hecho **no** llega aquí, porque eso se rechaza y se anota. Lo que llega aquí es una falla del sistema.

1. Busca la causa en la bitácora `/aws/lambda/buzon-procesador`. Cada falla dice el tipo de error: `{"suceso": "falla", "error": "ClientError"}`.
2. Arréglala.
3. Regresa los mensajes a la cola. Se puede repetir sin riesgo.

```sh
aws sqs start-message-move-task --source-arn "$(aws sqs get-queue-attributes \
  --queue-url "$(tofu -chdir=infra output -raw revision)" \
  --attribute-names QueueArn --query Attributes.QueueArn --output text)"
```

Hay 14 días para hacerlo antes de que los mensajes caduquen. Si caducan, los archivos siguen en `entrada/`.

## Sonó `buzon-cola-atrasada`

Un documento espera hace más de diez minutos. Puede ser una llegada muy grande, que se atiende sola, o que el procesador esté fallando y reintentando: revisa la bitácora igual que arriba.

## Quién se entera

Las alarmas avisan al tema SNS `buzon-alarmas`, que no trae a nadie suscrito.
