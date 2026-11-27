variable "name_prefix" {
  type = string
}

variable "enable_cognito" {
  type    = bool
  default = true
}

variable "mfa_configuration" {
  type    = string
  default = "ON"
}

variable "external_oidc_issuer" {
  type    = string
  default = ""
}

variable "enable_github_oidc" {
  type        = bool
  default     = true
  description = "Provision keyless GitHub Actions OIDC identity provider and least-privilege deploy role."
}

variable "github_repository" {
  type        = string
  default     = "medivora-ai/medivora-ai"
  description = "GitHub owner/repo allowed to assume the deployment OIDC IAM role."
}

variable "github_allowed_branches" {
  type        = list(string)
  default     = ["main"]
  description = "GitHub branches permitted to assume the deployment OIDC role."
}

variable "github_allowed_environments" {
  type        = list(string)
  default     = ["staging", "production"]
  description = "GitHub Actions deployment environments permitted to assume the OIDC role."
}

variable "ecr_repository_arns" {
  type    = list(string)
  default = []
}

variable "ecs_passrole_arns" {
  type    = list(string)
  default = []
}
