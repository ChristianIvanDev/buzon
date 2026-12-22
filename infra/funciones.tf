data "archive_file" "codigo" {
  type        = "zip"
  output_path = "${path.module}/build/buzon.zip"

  dynamic "source" {
    for_each = fileset("${path.module}/../buzon", "*.py")
    content {
      filename = "buzon/${source.value}"
      content  = file("${path.module}/../buzon/${source.value}")
    }
  }
}

locals {
  objetos = aws_s3_bucket.documentos.arn

  # Cada función solo puede tocar lo que usa. Las pruebas lo comprueban con estos mismos permisos.
  funciones = {
    procesador = {
      memoria = 256
      tiempo  = local.segundos_proceso
      permisos = [
        { acciones = ["s3:GetObject", "s3:GetObjectVersion", "s3:DeleteObjectVersion"], recursos = ["${local.objetos}/entrada/*"] },
        { acciones = ["s3:PutObject"], recursos = ["${local.objetos}/aceptados/*", "${local.objetos}/rechazados/*"] },
        { acciones = ["s3:DeleteObject"], recursos = ["${local.objetos}/aceptados/*"] },
        { acciones = ["s3:ListBucket"], recursos = [local.objetos] }, # sin él, S3 contesta 403 en vez de 404 si el archivo ya no está
        { acciones = ["dynamodb:PutItem", "dynamodb:GetItem"], recursos = [aws_dynamodb_table.registro.arn] },
        { acciones = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], recursos = [aws_sqs_queue.entrada.arn] },
      ]
    }
    api = {
      memoria = 256
      tiempo  = 10
      permisos = [
        { acciones = ["s3:PutObject"], recursos = ["${local.objetos}/entrada/*"] },
        { acciones = ["dynamodb:Query"], recursos = [aws_dynamodb_table.registro.arn, "${aws_dynamodb_table.registro.arn}/index/por_emisor"] },
      ]
    }
  }
}

data "aws_iam_policy_document" "asumir" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "funcion" {
  for_each = local.funciones

  dynamic "statement" {
    for_each = each.value.permisos
    content {
      actions   = statement.value.acciones
      resources = statement.value.recursos
    }
  }

  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.funcion[each.key].arn}:*"]
  }
}

resource "aws_cloudwatch_log_group" "funcion" {
  for_each          = local.funciones
  name              = "/aws/lambda/${var.nombre}-${each.key}"
  retention_in_days = 14
}

resource "aws_iam_role" "funcion" {
  for_each           = local.funciones
  name               = "${var.nombre}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.asumir.json
}

resource "aws_iam_role_policy" "funcion" {
  for_each = local.funciones
  name     = "permisos"
  role     = aws_iam_role.funcion[each.key].id
  policy   = data.aws_iam_policy_document.funcion[each.key].json
}

resource "aws_lambda_function" "funcion" {
  for_each         = local.funciones
  function_name    = "${var.nombre}-${each.key}"
  role             = aws_iam_role.funcion[each.key].arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "buzon.${each.key}.manejar"
  filename         = data.archive_file.codigo.output_path
  source_code_hash = data.archive_file.codigo.output_base64sha256
  memory_size      = each.value.memoria
  timeout          = each.value.tiempo

  environment {
    variables = {
      CUBETA = aws_s3_bucket.documentos.id
      TABLA  = aws_dynamodb_table.registro.name
    }
  }

  depends_on = [aws_iam_role_policy.funcion]
}

resource "aws_lambda_event_source_mapping" "cola" {
  event_source_arn        = aws_sqs_queue.entrada.arn
  function_name           = aws_lambda_function.funcion["procesador"].arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 10
  }
}
