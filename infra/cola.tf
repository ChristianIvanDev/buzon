locals {
  segundos_proceso = 30
}

resource "aws_sqs_queue" "revision" {
  name                      = "${var.nombre}-revision"
  message_retention_seconds = 14 * 24 * 3600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "entrada" {
  name                    = "${var.nombre}-entrada"
  sqs_managed_sse_enabled = true
  # AWS recomienda seis veces el tiempo de la función: menos haría que otro proceso tomara un mensaje aún en curso.
  visibility_timeout_seconds = 6 * local.segundos_proceso
  message_retention_seconds  = 4 * 24 * 3600

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.revision.arn
    maxReceiveCount     = var.intentos
  })
}

data "aws_iam_policy_document" "avisos" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.entrada.arn]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.documentos.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.actual.account_id]
    }
  }
}

resource "aws_sqs_queue_policy" "entrada" {
  queue_url = aws_sqs_queue.entrada.id
  policy    = data.aws_iam_policy_document.avisos.json
}

resource "aws_s3_bucket_notification" "llegadas" {
  bucket     = aws_s3_bucket.documentos.id
  depends_on = [aws_sqs_queue_policy.entrada]

  queue {
    queue_arn     = aws_sqs_queue.entrada.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "entrada/"
  }
}
