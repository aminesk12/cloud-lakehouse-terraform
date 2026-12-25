variable "env" {
  description = "Environment name, part of every resource name."
  type        = string
  validation {
    condition     = contains(["dev", "prod", "local"], var.env)
    error_message = "env must be dev, prod or local."
  }
}

variable "region" {
  type    = string
  default = "eu-west-3" # Paris
}

variable "max_vcpu" {
  description = "Hard limit for all Spark jobs together. Memory follows at 4 GB per vCPU."
  type        = number
  default     = 8
  validation {
    condition     = var.max_vcpu >= 4 && var.max_vcpu <= 64
    error_message = "max_vcpu must be between 4 and 64."
  }
}

variable "monthly_budget_usd" {
  type    = number
  default = 10
}

variable "alert_email" {
  description = "Receives budget alerts. Empty = no budget is created."
  type        = string
  default     = ""
}

variable "deletable" {
  description = "Allow terraform destroy to delete buckets that still hold data."
  type        = bool
  default     = false
}
