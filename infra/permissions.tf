# Each program has its own role with only what it uses.
data "aws_iam_policy_document" "lambda_may_use" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "program" {
  for_each           = local.programs
  name               = "kshetra-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_may_use.json
}

locals {
  data_files    = "${aws_s3_bucket.store["data"].arn}/*"
  database_user = "arn:aws:rds-db:${var.region}:${local.account}:dbuser:${var.database_resource_id}"
  parameters    = "arn:aws:ssm:${var.region}:${local.account}:parameter/kshetra"

  use_queue = {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.jobs.arn]
  }
  worker_database = {
    actions   = ["rds-db:connect"]
    resources = ["${local.database_user}/kshetra_worker"]
  }
  worker_parameters = {
    actions   = ["ssm:GetParametersByPath"]
    resources = ["${local.parameters}/worker", "${local.parameters}/worker/*"]
  }
  check_signature = {
    actions   = ["kms:Verify"]
    resources = [aws_kms_key.signing.arn]
  }

  permissions = {
    web = []

    api = [
      local.use_queue,
      {
        actions   = ["rds-db:connect"]
        resources = ["${local.database_user}/kshetra_api"]
      },
      {
        actions   = ["ssm:GetParametersByPath"]
        resources = ["${local.parameters}/api", "${local.parameters}/api/*"]
      },
      {
        actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
        resources = [aws_kms_key.app_data.arn]
      },
      {
        actions = [
          "cognito-idp:AdminCreateUser",
          "cognito-idp:AdminDeleteUser",
          "cognito-idp:AdminDisableUser",
          "cognito-idp:AdminSetUserPassword",
          "cognito-idp:AdminUserGlobalSignOut",
        ]
        resources = [aws_cognito_user_pool.people.arn]
      },
      # Removing a field removes its files.
      { actions = ["s3:ListBucket"], resources = [aws_s3_bucket.store["data"].arn] },
      { actions = ["s3:DeleteObject"], resources = [local.data_files] },
    ]

    worker = [
      local.use_queue, local.worker_database, local.worker_parameters, local.check_signature,
      {
        actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        resources = [aws_sqs_queue.jobs.arn]
      },
      { actions = ["s3:GetObject", "s3:PutObject"], resources = [local.data_files] },
      # Without this, a missing file looks like a refused one.
      { actions = ["s3:ListBucket"], resources = [aws_s3_bucket.store["data"].arn] },
    ]

    planner = [
      local.use_queue, local.worker_database, local.worker_parameters, local.check_signature,
    ]
  }
}

data "aws_iam_policy_document" "program" {
  for_each = local.permissions

  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.program[each.key].arn}:*"]
  }

  dynamic "statement" {
    for_each = each.value

    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role_policy" "program" {
  for_each = local.permissions
  name     = "use"
  role     = aws_iam_role.program[each.key].id
  policy   = data.aws_iam_policy_document.program[each.key].json
}
