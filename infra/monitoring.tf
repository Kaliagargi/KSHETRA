resource "aws_sns_topic" "alarms" {
  name = "kshetra-alarms"
}

resource "aws_sns_topic_subscription" "alarms" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# Numbers read from the programs' own log lines.
locals {
  log_metrics = {
    api_errors      = { program = "api", pattern = "{ $.event = \"request\" && $.status = 500 }", value = "1" }
    api_refused     = { program = "api", pattern = "{ $.event = \"request\" && $.status = 403 }", value = "1" }
    api_ms          = { program = "api", pattern = "{ $.event = \"request\" && $.ms >= 0 }", value = "$.ms" }
    sources_failed  = { program = "worker", pattern = "{ $.event = \"source_failed\" }", value = "1" }
    plans_completed = { program = "planner", pattern = "{ $.event = \"daily_plan\" }", value = "1" }
  }
}

resource "aws_cloudwatch_log_metric_filter" "program" {
  for_each       = local.log_metrics
  name           = each.key
  log_group_name = aws_cloudwatch_log_group.program[each.value.program].name
  pattern        = each.value.pattern

  metric_transformation {
    namespace = "Kshetra"
    name      = each.key
    value     = each.value.value
  }
}

# Ten alarms are free. `need` of `count` periods must be over the limit.
locals {
  cluster = { DBClusterIdentifier = split(".", var.database_host)[0] }

  alarms = {
    api-errors = {
      about     = "More than 5 crashed requests in 10 minutes"
      namespace = "Kshetra", metric = "api_errors", dimensions = {}
      statistic = "Sum", period = 600, above = 5
    }
    api-slow = {
      about     = "5% of requests take longer than 3 seconds for 10 minutes"
      namespace = "Kshetra", metric = "api_ms", dimensions = {}
      statistic = "p95", period = 300, above = 3000, need = 2, count = 2
    }
    api-refused = {
      about     = "Many refused requests; someone may be going around CloudFront"
      namespace = "Kshetra", metric = "api_refused", dimensions = {}
      statistic = "Sum", period = 600, above = 50
    }
    jobs-waiting = {
      about      = "A result has been waiting for more than 15 minutes"
      namespace  = "AWS/SQS", metric = "ApproximateAgeOfOldestMessage"
      dimensions = { QueueName = aws_sqs_queue.jobs.name }
      statistic  = "Maximum", period = 300, above = 900
    }
    jobs-failed = {
      about      = "A job failed 3 times and is in kshetra-jobs-failed"
      namespace  = "AWS/SQS", metric = "ApproximateNumberOfMessagesVisible"
      dimensions = { QueueName = aws_sqs_queue.failed.name }
      statistic  = "Maximum", period = 300, above = 0
    }
    sources-failing = {
      about     = "Weather or satellite data could not be read many times today"
      namespace = "Kshetra", metric = "sources_failed", dimensions = {}
      statistic = "Sum", period = 86400, above = 20
    }
    database-awake = {
      about     = "The database was awake for more than 5 hours in a day, which costs money"
      namespace = "AWS/RDS", metric = "ServerlessDatabaseCapacity", dimensions = local.cluster
      statistic = "Average", period = 300, above = 0, need = 60, count = 288
    }
    database-large = {
      about     = "The database is over 800 MB; the free size is 1 GB"
      namespace = "AWS/RDS", metric = "VolumeBytesUsed", dimensions = local.cluster
      statistic = "Maximum", period = 3600, above = 800000000
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "over" {
  for_each            = local.alarms
  alarm_name          = "kshetra-${each.key}"
  alarm_description   = each.value.about
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = startswith(each.value.statistic, "p") ? null : each.value.statistic
  extended_statistic  = startswith(each.value.statistic, "p") ? each.value.statistic : null
  period              = each.value.period
  comparison_operator = "GreaterThanThreshold"
  threshold           = each.value.above
  evaluation_periods  = try(each.value.count, 1)
  datapoints_to_alarm = try(each.value.need, 1)
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "no_daily_plan" {
  alarm_name          = "kshetra-no-daily-plan"
  alarm_description   = "The nightly update did not run in the last day"
  namespace           = "Kshetra"
  metric_name         = "plans_completed"
  statistic           = "Sum"
  period              = 86400
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  evaluation_periods  = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

# Credits are left out of the sum, so a warning comes while credits still pay for everything.
resource "aws_budgets_budget" "limit" {
  for_each = {
    month = { unit = "MONTHLY", usd = "15", warn_at = [66, 100] }
    total = { unit = "ANNUALLY", usd = "75", warn_at = [100] }
  }
  name         = "kshetra-${each.key}"
  budget_type  = "COST"
  time_unit    = each.value.unit
  limit_amount = each.value.usd
  limit_unit   = "USD"

  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = each.value.warn_at

    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alarm_email]
    }
  }
}
