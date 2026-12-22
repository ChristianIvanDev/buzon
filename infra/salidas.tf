output "cubeta" {
  value = aws_s3_bucket.documentos.id
}

output "tabla" {
  value = aws_dynamodb_table.registro.name
}

output "cola" {
  value = aws_sqs_queue.entrada.url
}

output "revision" {
  value = aws_sqs_queue.revision.url
}

output "roles" {
  value = { for nombre, rol in aws_iam_role.funcion : nombre => rol.arn }
}

output "api" {
  value = aws_apigatewayv2_stage.api.invoke_url
}
