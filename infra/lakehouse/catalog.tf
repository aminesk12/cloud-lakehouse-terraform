# The tables themselves are created by the jobs, which own their schema.
resource "aws_glue_catalog_database" "layer" {
  for_each     = toset(["bronze", "silver", "gold"])
  name         = "velib_${var.env}_${each.key}"
  location_uri = "s3://${aws_s3_bucket.this["lake"].id}/warehouse/${each.key}"
}

resource "aws_athena_workgroup" "analysts" {
  name          = local.name
  force_destroy = var.deletable
  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 1073741824 # 1 GB: stops an expensive query by mistake
    result_configuration {
      output_location = "s3://${aws_s3_bucket.this["artifacts"].id}/athena/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
