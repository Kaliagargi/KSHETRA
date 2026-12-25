output "app_url" {
  description = "The link to share."
  value       = local.app_url
}

# Put these in GitHub under Settings, Environments, pilot, Environment variables.
output "github_variables" {
  value = {
    APP_URL       = local.app_url
    AWS_REGION    = var.region
    DEPLOY_ROLE   = aws_iam_role.deploy.arn
    IMAGE_STORE   = split("/", aws_ecr_repository.program["api"].repository_url)[0]
    STATIC_BUCKET = aws_s3_bucket.store["static"].bucket
    DATABASE_HOST = var.database_host
  }
}

# For making the first admin from your own machine. See docs/deploy.md, step 7.
output "api_settings" {
  value = join("\n", [for name, value in local.api_settings : "export ${name}='${value}'"])
}

output "signing_key" {
  value = aws_kms_key.signing.arn
}
