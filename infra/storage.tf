# data: satellite files, private. static: the website's files, read only by CloudFront.
resource "aws_s3_bucket" "store" {
  for_each = toset(["data", "static"])
  bucket   = "kshetra-${each.key}-${local.unique}"
}

resource "aws_s3_bucket_public_access_block" "store" {
  for_each                = aws_s3_bucket.store
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "store" {
  for_each = aws_s3_bucket.store
  bucket   = each.value.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

data "aws_iam_policy_document" "store" {
  for_each = aws_s3_bucket.store

  statement {
    sid       = "OnlyOverTls"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value.arn, "${each.value.arn}/*"]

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

  dynamic "statement" {
    for_each = each.key == "static" ? [1] : []

    content {
      sid       = "OnlyThisCloudFront"
      actions   = ["s3:GetObject"]
      resources = ["${each.value.arn}/*"]

      principals {
        type        = "Service"
        identifiers = ["cloudfront.amazonaws.com"]
      }

      condition {
        test     = "StringEquals"
        variable = "aws:SourceArn"
        values   = [aws_cloudfront_distribution.app.arn]
      }
    }
  }
}

resource "aws_s3_bucket_policy" "store" {
  for_each   = aws_s3_bucket.store
  bucket     = each.value.id
  policy     = data.aws_iam_policy_document.store[each.key].json
  depends_on = [aws_s3_bucket_public_access_block.store]
}

# Program images.
resource "aws_ecr_repository" "program" {
  for_each             = toset(["web", "api", "worker"])
  name                 = "kshetra/${each.key}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "program" {
  for_each   = aws_ecr_repository.program
  repository = each.value.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 5 versions"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}

# app_data locks the keys of phone numbers. signing proves that a person approved a model.
resource "aws_kms_key" "app_data" {
  description             = "Kshetra app data"
  enable_key_rotation     = true
  deletion_window_in_days = 30

  lifecycle {
    prevent_destroy = true # without this key, saved phone numbers cannot be read again
  }
}

resource "aws_kms_key" "signing" {
  description              = "Kshetra model signatures"
  key_usage                = "SIGN_VERIFY"
  customer_master_key_spec = "ECC_NIST_P256"
  deletion_window_in_days  = 30
}

resource "aws_kms_alias" "key" {
  for_each = {
    app-data = aws_kms_key.app_data.key_id
    signing  = aws_kms_key.signing.key_id
  }
  name          = "alias/kshetra-${each.key}"
  target_key_id = each.value
}
