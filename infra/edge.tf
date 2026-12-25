# One address for everything: CloudFront, then API Gateway, then the web or api program.
resource "aws_apigatewayv2_api" "app" {
  name          = "kshetra"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_stage" "app" {
  api_id      = aws_apigatewayv2_api.app.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = 20
    throttling_burst_limit = 40
  }
}

resource "aws_apigatewayv2_integration" "program" {
  for_each               = toset(["web", "api"])
  api_id                 = aws_apigatewayv2_api.app.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_alias.live[each.key].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "program" {
  for_each = {
    "ANY /api/{proxy+}" = "api"
    "$default"          = "web"
  }
  api_id    = aws_apigatewayv2_api.app.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.program[each.value].id}"
}

resource "aws_lambda_permission" "gateway" {
  for_each      = toset(["web", "api"])
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.program[each.key].function_name
  qualifier     = aws_lambda_alias.live[each.key].name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.app.execution_arn}/*/*"
}

data "aws_cloudfront_cache_policy" "managed" {
  for_each = toset(["CachingDisabled", "CachingOptimized"])
  name     = "Managed-${each.key}"
}

data "aws_cloudfront_origin_request_policy" "all_but_host" {
  name = "Managed-AllViewerExceptHostHeader"
}

data "aws_cloudfront_response_headers_policy" "security" {
  name = "Managed-SecurityHeadersPolicy"
}

resource "aws_cloudfront_origin_access_control" "static" {
  name                              = "kshetra-static"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_distribution" "app" {
  comment         = "Kshetra"
  enabled         = true
  is_ipv6_enabled = true
  http_version    = "http2and3"
  price_class     = "PriceClass_200" # includes India

  origin {
    origin_id   = "programs"
    domain_name = replace(aws_apigatewayv2_api.app.api_endpoint, "https://", "")

    # The API refuses requests without it, so nobody can go around CloudFront.
    custom_header {
      name  = "X-Origin-Secret"
      value = random_password.secret["origin"].result
    }

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 30
    }
  }

  origin {
    origin_id                = "static"
    domain_name              = aws_s3_bucket.store["static"].bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.static.id
  }

  # Pages and the API are for one person each, so they are never stored here.
  default_cache_behavior {
    target_origin_id         = "programs"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    compress                 = true
    cache_policy_id          = data.aws_cloudfront_cache_policy.managed["CachingDisabled"].id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_but_host.id
  }

  dynamic "ordered_cache_behavior" {
    for_each = ["/_next/static/*", "/maplibre/*"]

    content {
      path_pattern               = ordered_cache_behavior.value
      target_origin_id           = "static"
      viewer_protocol_policy     = "redirect-to-https"
      allowed_methods            = ["GET", "HEAD"]
      cached_methods             = ["GET", "HEAD"]
      compress                   = true
      cache_policy_id            = data.aws_cloudfront_cache_policy.managed["CachingOptimized"].id
      response_headers_policy_id = data.aws_cloudfront_response_headers_policy.security.id
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
