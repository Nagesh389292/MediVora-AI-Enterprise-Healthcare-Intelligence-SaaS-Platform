terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Project            = "medivora-ai"
      Environment        = var.environment
      DeploymentProfile  = var.deployment_profile
      ClinicalValidation = "SYNTHETIC_WORKFLOW_VALIDATION_ONLY"
      ManagedBy          = "terraform"
    }
  }
}

module "stack" {
  source               = "../../modules/stack"
  environment          = var.environment
  deployment_profile   = var.deployment_profile
  azs                  = var.azs
  alert_email          = var.alert_email
  backend_image_tag    = var.backend_image_tag
  worker_image_tag     = var.worker_image_tag
  acm_certificate_arn  = var.acm_certificate_arn
  route53_zone_id      = var.route53_zone_id
  api_domain_name      = var.api_domain_name
  frontend_aliases     = var.frontend_aliases
  external_oidc_issuer = var.external_oidc_issuer
}
