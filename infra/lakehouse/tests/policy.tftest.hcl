# Rules that must never break. No AWS account needed.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::mock" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_emrserverless_application" {
    defaults = { arn = "arn:aws:emr-serverless:eu-west-3:123456789012:/applications/mock" }
  }
}

variables {
  env = "dev"
}

run "buckets_are_private" {
  assert {
    condition = alltrue([for b in aws_s3_bucket_public_access_block.this :
    b.block_public_acls && b.block_public_policy && b.ignore_public_acls && b.restrict_public_buckets])
    error_message = "Every bucket must block public access."
  }
  assert {
    condition     = length(aws_s3_bucket_policy.tls_only) == length(aws_s3_bucket.this)
    error_message = "Every bucket must refuse unencrypted connections."
  }
}

run "nothing_is_billed_between_jobs" {
  assert {
    condition = (one(aws_emrserverless_application.spark.auto_stop_configuration).enabled
    && length(aws_emrserverless_application.spark.initial_capacity) == 0)
    error_message = "Spark must stop by itself and keep no warm workers."
  }
}

run "policies_have_no_wildcard" {
  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.job.policy, aws_iam_policy.orchestrator.policy] : [
        for s in jsondecode(p).Statement : [
          for v in flatten([s.Action, s.Resource]) : v != "*" && !endswith(v, ":*")
        ]
      ]
    ]))
    error_message = "No statement may allow every action or every resource."
  }
}

run "prod_data_survives_destroy" {
  command = plan
  variables {
    env = "prod"
  }
  assert {
    condition     = alltrue([for b in aws_s3_bucket.this : !b.force_destroy])
    error_message = "Production buckets must not be deletable while they hold data."
  }
}

run "unknown_environment_is_refused" {
  command = plan
  variables {
    env = "production"
  }
  expect_failures = [var.env]
}
