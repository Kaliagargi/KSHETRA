# Secrets live encrypted in Parameter Store. A program reads only its own folder, once, when
# it starts. Terraform makes these values, so its state file must stay private too.
resource "random_password" "secret" {
  for_each = toset(["csrf", "origin"])
  length   = 48
  special  = false
}

locals {
  made_secrets = {
    "api/csrf_secret"           = random_password.secret["csrf"].result
    "api/origin_secret"         = random_password.secret["origin"].result
    "api/cognito_client_secret" = aws_cognito_user_pool_client.app.client_secret
  }
  # Filled in by a person with one command. Until then the program works without the service.
  given_secrets = toset([
    "worker/langsearch_api_key",
    "worker/copernicus_client_id",
    "worker/copernicus_client_secret",
  ])
}

resource "aws_ssm_parameter" "made" {
  for_each = toset(keys(local.made_secrets))
  name     = "/kshetra/${each.key}"
  type     = "SecureString"
  value    = local.made_secrets[each.key]
}

resource "aws_ssm_parameter" "given" {
  for_each = local.given_secrets
  name     = "/kshetra/${each.key}"
  type     = "SecureString"
  value    = "unset"

  lifecycle {
    ignore_changes = [value]
  }
}
