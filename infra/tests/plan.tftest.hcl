# Builds the whole plan with a pretend AWS: no account, no cost. Run: terraform test
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
  mock_resource "aws_apigatewayv2_api" {
    defaults = {
      api_endpoint  = "https://api.example.com"
      execution_arn = "arn:aws:execute-api:ap-south-1:000000000000:x"
    }
  }
  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn         = "arn:aws:cloudfront::000000000000:distribution/X"
      domain_name = "x.cloudfront.net"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/x" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::000000000000:oidc-provider/x" }
  }
  mock_resource "aws_lambda_function" {
    defaults = {
      arn     = "arn:aws:lambda:ap-south-1:000000000000:function:x"
      version = "1"
    }
  }
  mock_resource "aws_lambda_alias" {
    defaults = {
      arn        = "arn:aws:lambda:ap-south-1:000000000000:function:x:live"
      invoke_arn = "arn:aws:apigateway:ap-south-1:lambda:path/x"
    }
  }
  mock_resource "aws_sqs_queue" {
    defaults = { arn = "arn:aws:sqs:ap-south-1:000000000000:x" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-south-1:000000000000:x" }
  }
  mock_resource "aws_kms_key" {
    defaults = { key_id = "x", arn = "arn:aws:kms:ap-south-1:000000000000:key/x" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::x" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:ap-south-1:000000000000:log-group:x" }
  }
}

variables {
  image_tag            = "first"
  alarm_email          = "someone@example.org"
  database_host        = "kshetra.cluster-x.ap-south-1.rds.amazonaws.com"
  database_resource_id = "cluster-X"
}

run "first_plan" {
  command = plan
}

run "everything" {
  assert {
    condition     = output.app_url == "https://x.cloudfront.net"
    error_message = "The link is the CloudFront address."
  }

  assert {
    condition     = local.worker_settings.ALLOW_UNSIGNED_MODEL == "false"
    error_message = "An unsigned model needs a person's yes."
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.over) + 1 <= 10
    error_message = "Only ten alarms are free."
  }

  assert {
    condition     = alltrue([for b in aws_s3_bucket_public_access_block.store : b.restrict_public_buckets])
    error_message = "No bucket may be public."
  }

  assert {
    condition = alltrue([
      for f in aws_lambda_function.program : !can(regex("(?i)secret", join(" ", keys(f.environment[0].variables))))
    ])
    error_message = "Secrets belong in Parameter Store, not in a function's settings."
  }

  assert {
    condition     = length(local.permissions.web) == 0
    error_message = "The website program needs no access to anything."
  }
}
