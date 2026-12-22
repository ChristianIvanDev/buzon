data "aws_caller_identity" "actual" {}

resource "aws_s3_bucket" "documentos" {
  bucket = "${var.nombre}-documentos-${data.aws_caller_identity.actual.account_id}"
}

# Con versiones, el procesador borra justo el archivo que leyó y no uno que llegó después con el mismo nombre.
resource "aws_s3_bucket_versioning" "documentos" {
  bucket = aws_s3_bucket.documentos.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "documentos" {
  bucket                  = aws_s3_bucket.documentos.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "documentos" {
  bucket = aws_s3_bucket.documentos.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

data "aws_iam_policy_document" "solo_https" {
  statement {
    sid       = "SoloHttps"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.documentos.arn, "${aws_s3_bucket.documentos.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "documentos" {
  count      = var.simulador ? 0 : 1 # el simulador corre sin HTTPS
  bucket     = aws_s3_bucket.documentos.id
  policy     = data.aws_iam_policy_document.solo_https.json
  depends_on = [aws_s3_bucket_public_access_block.documentos]
}

resource "aws_s3_bucket_lifecycle_configuration" "documentos" {
  bucket     = aws_s3_bucket.documentos.id
  depends_on = [aws_s3_bucket_versioning.documentos]

  rule {
    id     = "rechazados"
    status = "Enabled"
    filter {
      prefix = "rechazados/"
    }
    expiration {
      days = var.dias_rechazados
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }

  rule {
    id     = "restos"
    status = "Enabled"
    filter {
      prefix = ""
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
    expiration {
      expired_object_delete_marker = true
    }
    # Copias repetidas o retiradas: la versión vigente nunca caduca por esta regla.
    noncurrent_version_expiration {
      noncurrent_days = 7
    }
  }
}

resource "aws_dynamodb_table" "registro" {
  name                        = "${var.nombre}-registro"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "pk"
  range_key                   = "sk"
  deletion_protection_enabled = !var.simulador

  dynamic "attribute" {
    for_each = ["pk", "sk", "emisor_pk", "emisor_sk"]
    content {
      name = attribute.value
      type = "S"
    }
  }

  global_secondary_index {
    name            = "por_emisor"
    projection_type = "ALL"

    key_schema {
      attribute_name = "emisor_pk"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "emisor_sk"
      key_type       = "RANGE"
    }
  }

  point_in_time_recovery {
    enabled = true
  }
}
