variable "name_prefix" {
  type = string
}

variable "kms_key_arn" {
  type = string
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "object_lock_enabled" {
  type        = bool
  default     = false
  description = "Enable S3 Object Lock (GOVERNANCE WORM retention) for immutable ML model artifacts."
}

variable "object_lock_retention_days" {
  type        = number
  default     = 365
  description = "Default Object Lock retention period in days when object_lock_enabled is true."
}

variable "noncurrent_glacier_days" {
  type        = number
  default     = 30
  description = "Days before noncurrent S3 object versions transition to GLACIER."
}

variable "noncurrent_expiration_days" {
  type        = number
  default     = 90
  description = "Days before noncurrent S3 object versions expire."
}
