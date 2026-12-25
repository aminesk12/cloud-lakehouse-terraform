terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
  # Bucket, key and region are given to terraform init (see .github/workflows/deploy.yml)
  backend "s3" {
    use_lockfile = true # two people cannot apply at the same time
    encrypt      = true
  }
}

provider "aws" {
  region            = var.region
  s3_use_path_style = var.env == "local" # needed by the simulator
  default_tags {
    # The simulator does not remember every tag, which would look like a change on each plan
    tags = var.env == "local" ? {} : {
      project    = "velib-lakehouse"
      env        = var.env
      managed_by = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name       = "velib-lakehouse-${var.env}"
  account_id = data.aws_caller_identity.current.account_id
}
