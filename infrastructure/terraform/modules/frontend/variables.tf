variable "name_prefix" {
  type = string
}

variable "alb_dns_name" {
  type = string
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "acm_certificate_arn" {
  type    = string
  default = ""
}

variable "aliases" {
  type    = list(string)
  default = []
}

variable "kms_key_arn" {
  type        = string
  description = "Customer Managed KMS Key ARN for S3 SPA and access logs encryption"
}

variable "cloudfront_waf_acl_id" {
  type        = string
  default     = ""
  description = "Optional us-east-1 CLOUDFRONT-scoped WAFv2 WebACL ARN"
}
