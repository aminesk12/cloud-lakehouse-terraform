output "airflow_environment" {
  description = "Variables that point Airflow at this environment."
  value = {
    LAKE_ENV           = var.env
    LAKE_BUCKET        = aws_s3_bucket.this["lake"].id
    ARTIFACTS_BUCKET   = aws_s3_bucket.this["artifacts"].id
    EMR_APPLICATION_ID = aws_emrserverless_application.spark.id
    EMR_JOB_ROLE_ARN   = aws_iam_role.job.arn
  }
}

output "artifacts_bucket" {
  value = aws_s3_bucket.this["artifacts"].id
}

output "orchestrator_policy_arn" {
  value = aws_iam_policy.orchestrator.arn
}
