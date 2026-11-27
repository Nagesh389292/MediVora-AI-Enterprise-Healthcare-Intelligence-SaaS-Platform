variable "aws_region" {
  type    = string
  default = "ap-south-1"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "deployment_profile" {
  type        = string
  default     = "portfolio_demo"
  description = "portfolio_demo (cost-conscious synthetic demo) | enterprise_ha (Multi-AZ + WAF + autoscale)"
  validation {
    condition     = contains(["portfolio_demo", "enterprise_ha"], var.deployment_profile)
    error_message = "deployment_profile must be either portfolio_demo or enterprise_ha."
  }
}

variable "azs" {
  type    = list(string)
  default = ["ap-south-1a", "ap-south-1b"]
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "backend_image_tag" {
  type    = string
  default = "latest"
}

variable "worker_image_tag" {
  type    = string
  default = "latest"
}

variable "acm_certificate_arn" {
  type    = string
  default = ""
}

variable "route53_zone_id" {
  type    = string
  default = ""
}

variable "api_domain_name" {
  type    = string
  default = ""
}

variable "frontend_aliases" {
  type    = list(string)
  default = []
}

variable "external_oidc_issuer" {
  type    = string
  default = ""
}
