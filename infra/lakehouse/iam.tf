locals {
  glue = "arn:aws:glue:${var.region}:${local.account_id}"
  glue_resources = concat(
    ["${local.glue}:catalog"],
    [for db in aws_glue_catalog_database.layer : "${local.glue}:database/${db.name}"],
    [for db in aws_glue_catalog_database.layer : "${local.glue}:table/${db.name}/*"],
  )
  lake_access = [
    {
      Sid      = "ListLake"
      Effect   = "Allow"
      Action   = ["s3:ListBucket", "s3:GetBucketLocation"]
      Resource = aws_s3_bucket.this["lake"].arn
    },
    {
      Sid      = "LakeFiles"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      Resource = "${aws_s3_bucket.this["lake"].arn}/warehouse/*"
    },
    {
      Sid    = "IcebergTables"
      Effect = "Allow"
      Action = [
        "glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables",
        "glue:CreateTable", "glue:UpdateTable",
      ]
      Resource = local.glue_resources
    },
  ]
}

# What the Spark jobs may do
resource "aws_iam_role" "job" {
  name = "${local.name}-job"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "emr-serverless.amazonaws.com" }
      Action    = "sts:AssumeRole"
      # Without this, another AWS customer's application could try to use the role
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "job" {
  name = "lake-access"
  role = aws_iam_role.job.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.lake_access, [
      {
        Sid      = "ReadCodeAndWriteLogs"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.this["artifacts"].arn}/*"
      },
      {
        Sid      = "ListArtifacts"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.this["artifacts"].arn
      },
    ])
  })
}

# What Airflow may do: land raw data and start jobs. Attach it to the identity Airflow runs as.
resource "aws_iam_policy" "orchestrator" {
  name = "${local.name}-orchestrator"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.lake_access, [
      {
        Sid      = "StartJobs"
        Effect   = "Allow"
        Action   = ["emr-serverless:StartJobRun", "emr-serverless:StartApplication"]
        Resource = aws_emrserverless_application.spark.arn
      },
      {
        Sid      = "FollowJobs"
        Effect   = "Allow"
        Action   = ["emr-serverless:GetJobRun", "emr-serverless:CancelJobRun"]
        Resource = "${aws_emrserverless_application.spark.arn}/jobruns/*"
      },
      {
        Sid       = "GiveJobsTheirRole"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = aws_iam_role.job.arn
        Condition = { StringEquals = { "iam:PassedToService" = "emr-serverless.amazonaws.com" } }
      },
    ])
  })
}
