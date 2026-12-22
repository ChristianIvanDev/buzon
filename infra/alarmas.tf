resource "aws_sns_topic" "alarmas" {
  name = "${var.nombre}-alarmas"
}

resource "aws_cloudwatch_metric_alarm" "revision" {
  alarm_name          = "${var.nombre}-mensajes-por-revisar"
  alarm_description   = "Hay mensajes que fallaron todos sus intentos. Ver docs/OPERACION.md."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.revision.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarmas.arn]
}

resource "aws_cloudwatch_metric_alarm" "atraso" {
  alarm_name          = "${var.nombre}-cola-atrasada"
  alarm_description   = "Un documento lleva más de diez minutos esperando."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = aws_sqs_queue.entrada.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "GreaterThanThreshold"
  threshold           = 600
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarmas.arn]
}
