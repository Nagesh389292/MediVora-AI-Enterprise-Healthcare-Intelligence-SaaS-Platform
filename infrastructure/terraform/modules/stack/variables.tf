variable "environment" {
  type = string
}

variable "deployment_profile" {
  type = string
}

variable "azs" {
  type = list(string)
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

variable "external_oidc_cidrs" {
  type    = list(string)
  default = []
}

variable "cloudfront_waf_acl_id" {
  type    = string
  default = ""
}
