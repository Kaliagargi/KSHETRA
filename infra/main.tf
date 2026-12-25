# One file per part of the system: edge, web, api, worker, database, storage, login,
# monitoring, deploy. How to use them: docs/deploy.md.
terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }

  # The bucket name is given to `terraform init`, so it is not in this public repository.
  backend "s3" {
    key          = "pilot/terraform.tfstate"
    region       = "ap-south-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = { project = "kshetra" }
  }
}

data "aws_caller_identity" "me" {}

# Bucket names and the login address must be unique in the world.
resource "random_id" "unique" {
  byte_length = 4
}

locals {
  account = data.aws_caller_identity.me.account_id
  unique  = random_id.unique.hex
  app_url = "https://${aws_cloudfront_distribution.app.domain_name}"
}
