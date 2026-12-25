# Local runs keep their state on disk. Real environments use S3.
terraform {
  backend "local" {}
}
