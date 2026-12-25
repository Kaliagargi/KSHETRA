# The four Lambda functions: web, api, worker and planner (same image as the worker).
locals {
  database = {
    DATABASE_HOST = var.database_host
    # A stopped database needs up to about 15 seconds to start.
    DATABASE_CONNECT_TIMEOUT_S = "8"
  }

  worker_settings = merge(local.database, {
    APP_ENV                    = "pilot"
    PROGRAM                    = "worker"
    APP_BASE_URL               = local.app_url
    PARAMETER_PATH             = "/kshetra/worker"
    CENTRE_NAME                = var.centre_name
    DATABASE_USER              = "kshetra_worker"
    DATABASE_CONNECT_TIMEOUT_S = "40"
    JOB_QUEUE_URL              = aws_sqs_queue.jobs.url
    DATA_BUCKET                = aws_s3_bucket.store["data"].bucket
    SIGNING_KEY_ID             = aws_kms_key.signing.arn
    ALLOW_UNSIGNED_MODEL       = tostring(var.allow_unsigned_model)
    MODEL_FOLDER               = "/app/models/v0.1"
  })

  api_settings = merge(local.database, {
    APP_ENV           = "pilot"
    APP_BASE_URL      = local.app_url
    PARAMETER_PATH    = "/kshetra/api"
    CENTRE_NAME       = var.centre_name
    DATABASE_USER     = "kshetra_api"
    JOB_QUEUE_URL     = aws_sqs_queue.jobs.url
    DATA_BUCKET       = aws_s3_bucket.store["data"].bucket
    APP_DATA_KEY_ID   = aws_kms_key.app_data.arn
    COGNITO_POOL_ID   = aws_cognito_user_pool.people.id
    COGNITO_CLIENT_ID = aws_cognito_user_pool_client.app.id
    COGNITO_DOMAIN    = "https://${aws_cognito_user_pool_domain.login.domain}.auth.${var.region}.amazoncognito.com"
  })

  programs = {
    web = {
      image    = "web", memory = 1024, timeout = 25, command = null
      settings = { MAP_STYLE_URL = var.map_style_url }
    }
    api = {
      image    = "api", memory = 1024, timeout = 25, command = null
      settings = local.api_settings
    }
    worker = {
      image    = "worker", memory = 2048, timeout = 300, command = null
      settings = local.worker_settings
    }
    planner = {
      image    = "worker", memory = 1024, timeout = 60, command = ["kshetra.worker.main.plan"]
      settings = local.worker_settings
    }
  }
}

resource "aws_cloudwatch_log_group" "program" {
  for_each          = local.programs
  name              = "/kshetra/${each.key}"
  retention_in_days = 30
}

resource "aws_lambda_function" "program" {
  for_each      = local.programs
  function_name = "kshetra-${each.key}"
  role          = aws_iam_role.program[each.key].arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.program[each.value.image].repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  memory_size   = each.value.memory
  timeout       = each.value.timeout
  publish       = true

  environment {
    variables = each.value.settings
  }

  dynamic "image_config" {
    for_each = each.value.command == null ? [] : [each.value.command]

    content {
      command = image_config.value
    }
  }

  logging_config {
    log_format = "Text" # each line is already JSON, written by the app
    log_group  = aws_cloudwatch_log_group.program[each.key].name
  }

  lifecycle {
    ignore_changes = [image_uri] # new versions come from the deploy workflow
  }

  depends_on = [aws_iam_role_policy.program]
}

# Everything calls the name `live`, so a release or a way back only moves this name.
# After Terraform changes a setting, run the deploy workflow to make it live.
resource "aws_lambda_alias" "live" {
  for_each         = local.programs
  name             = "live"
  function_name    = aws_lambda_function.program[each.key].function_name
  function_version = aws_lambda_function.program[each.key].version

  lifecycle {
    ignore_changes = [function_version]
  }
}
