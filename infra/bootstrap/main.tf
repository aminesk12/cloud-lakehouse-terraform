# Run once by a person, before anything else: the state bucket and the roles that
# let GitHub deploy without storing an AWS key.
terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

variable "github_repository" {
  type    = string
  default = "aminesk12/cloud-lakehouse-terraform"
}

variable "region" {
  type    = string
  default = "eu-west-3"
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}

resource "aws_s3_bucket" "state" {
  bucket = "velib-lakehouse-tfstate-${local.account_id}"
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled" # an earlier state can be recovered
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "deploy" {
  for_each             = toset(["dev", "prod"])
  name                 = "velib-lakehouse-${each.key}-deploy"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = { StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        # Only a job that passed this GitHub environment's approval rules
        "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:environment:${each.key}"
      } }
    }]
  })
}

# Limited by name to its own environment: the dev role cannot touch prod.
resource "aws_iam_role_policy" "deploy" {
  for_each = aws_iam_role.deploy
  name     = "deploy"
  role     = each.value.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "OwnBuckets"
        Effect = "Allow"
        Action = [
          "s3:CreateBucket", "s3:DeleteBucket", "s3:ListBucket", "s3:ListBucketVersions",
          "s3:GetBucket*", "s3:PutBucket*", "s3:DeleteBucketPolicy",
          "s3:GetEncryptionConfiguration", "s3:PutEncryptionConfiguration",
          "s3:GetLifecycleConfiguration", "s3:PutLifecycleConfiguration",
          "s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration",
          "s3:ListTagsForResource", "s3:TagResource", "s3:UntagResource",
          "s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion",
        ]
        Resource = [
          "arn:aws:s3:::velib-lakehouse-${each.key}-${local.account_id}-*",
          "arn:aws:s3:::velib-lakehouse-${each.key}-${local.account_id}-*/*",
        ]
      },
      {
        Sid      = "OwnState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.state.arn}/${each.key}/*"
      },
      {
        Sid      = "ListState"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.state.arn
      },
      {
        Sid    = "OwnIdentities"
        Effect = "Allow"
        Action = [
          "iam:GetRole", "iam:CreateRole", "iam:DeleteRole", "iam:UpdateAssumeRolePolicy", "iam:TagRole",
          "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole",
          "iam:GetRolePolicy", "iam:PutRolePolicy", "iam:DeleteRolePolicy",
          "iam:GetPolicy", "iam:CreatePolicy", "iam:DeletePolicy", "iam:TagPolicy",
          "iam:GetPolicyVersion", "iam:ListPolicyVersions", "iam:CreatePolicyVersion", "iam:DeletePolicyVersion",
        ]
        Resource = [
          "arn:aws:iam::${local.account_id}:role/velib-lakehouse-${each.key}-job",
          "arn:aws:iam::${local.account_id}:policy/velib-lakehouse-${each.key}-orchestrator",
        ]
      },
      {
        Sid    = "OwnCatalog"
        Effect = "Allow"
        Action = "glue:*"
        Resource = [
          "arn:aws:glue:${var.region}:${local.account_id}:catalog",
          "arn:aws:glue:${var.region}:${local.account_id}:database/velib_${each.key}_*",
          "arn:aws:glue:${var.region}:${local.account_id}:table/velib_${each.key}_*",
        ]
      },
      {
        Sid    = "OwnWorkgroupAndBudget"
        Effect = "Allow"
        Action = ["athena:*", "budgets:*"]
        Resource = [
          "arn:aws:athena:${var.region}:${local.account_id}:workgroup/velib-lakehouse-${each.key}",
          "arn:aws:budgets::${local.account_id}:budget/velib-lakehouse-${each.key}",
        ]
      },
      {
        # EMR application ids are random, so they cannot be limited by name
        Sid      = "SparkApplications"
        Effect   = "Allow"
        Action   = "emr-serverless:*"
        Resource = "arn:aws:emr-serverless:${var.region}:${local.account_id}:/*"
      },
      {
        Sid       = "FirstEmrApplication"
        Effect    = "Allow"
        Action    = "iam:CreateServiceLinkedRole"
        Resource  = "arn:aws:iam::${local.account_id}:role/aws-service-role/ops.emr-serverless.amazonaws.com/*"
        Condition = { StringEquals = { "iam:AWSServiceName" = "ops.emr-serverless.amazonaws.com" } }
      },
    ]
  })
}

output "state_bucket" {
  value = aws_s3_bucket.state.id
}

output "deploy_role_arns" {
  value = { for env, role in aws_iam_role.deploy : env => role.arn }
}
