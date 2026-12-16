terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = ">= 2.4"
    }
  }
}

locals {
  local_mode = var.local_endpoint != ""
}

provider "aws" {
  region = var.region

  # Local mode: every AWS call goes to the Moto simulator instead of a real account.
  access_key                  = local.local_mode ? "test" : null
  secret_key                  = local.local_mode ? "test" : null
  skip_credentials_validation = local.local_mode
  skip_metadata_api_check     = local.local_mode
  skip_requesting_account_id  = local.local_mode

  dynamic "endpoints" {
    for_each = local.local_mode ? [var.local_endpoint] : []
    content {
      apigatewayv2 = endpoints.value
      cloudwatch   = endpoints.value
      cognitoidp   = endpoints.value
      dynamodb     = endpoints.value
      iam          = endpoints.value
      lambda       = endpoints.value
      logs         = endpoints.value
      sns          = endpoints.value
      sts          = endpoints.value
    }
  }

  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
    }
  }
}
