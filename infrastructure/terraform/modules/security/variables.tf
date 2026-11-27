variable "name_prefix" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "kms_key_arn" {
  type = string
}

variable "enable_waf" {
  type    = bool
  default = false
}

variable "allowed_alb_cidrs" {
  type    = list(string)
  default = ["0.0.0.0/0"]
}

variable "vpc_cidr" {
  type        = string
  default     = "10.20.0.0/16"
  description = "VPC CIDR block for private VPC interface endpoint HTTPS egress"
}

variable "s3_prefix_list_id" {
  type        = string
  default     = ""
  description = "Managed S3 Gateway Endpoint prefix list ID for private bucket access"
}

variable "external_oidc_cidrs" {
  type        = list(string)
  default     = []
  description = "Optional explicit IdP JWKS CIDR allowlist if external OIDC discovery sits outside AWS"
}
