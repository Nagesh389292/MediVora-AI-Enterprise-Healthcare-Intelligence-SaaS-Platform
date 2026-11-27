terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

locals {
  name_prefix   = "medivora-${var.environment}"
  is_enterprise = var.deployment_profile == "enterprise_ha"
}

module "kms" {
  source      = "../kms"
  name_prefix = local.name_prefix
}

module "networking" {
  source                 = "../networking"
  name_prefix            = local.name_prefix
  azs                    = var.azs
  single_nat_gateway     = !local.is_enterprise
  enable_flow_logs       = true
  flow_logs_traffic_type = local.is_enterprise ? "ALL" : "REJECT"
  kms_key_arn            = module.kms.kms_key_arn
}

module "security" {
  source              = "../security"
  name_prefix         = local.name_prefix
  vpc_id              = module.networking.vpc_id
  vpc_cidr            = module.networking.vpc_cidr
  s3_prefix_list_id   = module.networking.s3_prefix_list_id
  external_oidc_cidrs = var.external_oidc_cidrs
  kms_key_arn         = module.kms.kms_key_arn
  enable_waf          = local.is_enterprise
}

module "ecr" {
  source      = "../ecr"
  name_prefix = local.name_prefix
  kms_key_arn = module.kms.kms_key_arn
}

module "storage" {
  source        = "../storage"
  name_prefix   = local.name_prefix
  kms_key_arn   = module.kms.kms_key_arn
  force_destroy = !local.is_enterprise
}

module "messaging" {
  source      = "../messaging"
  name_prefix = local.name_prefix
  kms_key_arn = module.kms.kms_key_arn
}

module "rds" {
  source                  = "../rds"
  name_prefix             = local.name_prefix
  subnet_ids              = module.networking.isolated_db_subnet_ids
  security_group_ids      = [module.security.rds_sg_id]
  kms_key_arn             = module.kms.kms_key_arn
  instance_class          = local.is_enterprise ? "db.t4g.medium" : "db.t4g.micro"
  allocated_storage       = local.is_enterprise ? 50 : 20
  multi_az                = local.is_enterprise
  backup_retention_period = local.is_enterprise ? 35 : 7
  deletion_protection     = true
  skip_final_snapshot     = !local.is_enterprise
}

module "identity" {
  source               = "../identity"
  name_prefix          = local.name_prefix
  enable_cognito       = var.external_oidc_issuer == ""
  mfa_configuration    = local.is_enterprise ? "ON" : "OPTIONAL"
  external_oidc_issuer = var.external_oidc_issuer
  ecr_repository_arns  = values(module.ecr.repository_arns)
  ecs_passrole_arns    = [module.security.ecs_execution_role_arn, module.security.ecs_task_role_arn]
}

module "ecs" {
  source                    = "../ecs"
  name_prefix               = local.name_prefix
  vpc_id                    = module.networking.vpc_id
  public_subnet_ids         = module.networking.public_subnet_ids
  private_subnet_ids        = module.networking.private_app_subnet_ids
  alb_sg_id                 = module.security.alb_sg_id
  ecs_sg_id                 = module.security.ecs_sg_id
  kms_key_arn               = module.kms.kms_key_arn
  ecs_execution_role_arn    = module.security.ecs_execution_role_arn
  ecs_task_role_arn         = module.security.ecs_task_role_arn
  ecs_task_role_id          = module.security.ecs_task_role_id
  backend_image             = "${module.ecr.repository_urls["backend"]}:${var.backend_image_tag}"
  worker_image              = "${module.ecr.repository_urls["worker"]}:${var.worker_image_tag}"
  app_runtime_secret_arn    = module.security.app_runtime_secret_arn
  migration_secret_arn      = module.security.migration_secret_arn
  model_bucket_id           = module.storage.bucket_id
  model_bucket_arn          = module.storage.bucket_arn
  sqs_queue_url             = module.messaging.queue_url
  sqs_queue_arn             = module.messaging.queue_arn
  oidc_issuer_url           = module.identity.oidc_issuer_url
  oidc_jwks_url             = module.identity.jwks_url
  waf_acl_arn               = module.security.waf_acl_arn
  acm_certificate_arn       = var.acm_certificate_arn
  route53_zone_id           = var.route53_zone_id
  api_domain_name           = var.api_domain_name
  backend_cpu               = local.is_enterprise ? 1024 : 512
  backend_memory            = local.is_enterprise ? 2048 : 1024
  min_capacity              = local.is_enterprise ? 2 : 1
  max_capacity              = local.is_enterprise ? 6 : 1
  db_pool_size              = local.is_enterprise ? 10 : 5
  db_max_overflow           = local.is_enterprise ? 10 : 5
  enable_container_insights = true
}

module "frontend" {
  source                = "../frontend"
  name_prefix           = local.name_prefix
  alb_dns_name          = module.ecs.alb_dns_name
  kms_key_arn           = module.kms.kms_key_arn
  cloudfront_waf_acl_id = var.cloudfront_waf_acl_id
  force_destroy         = !local.is_enterprise
  acm_certificate_arn   = var.acm_certificate_arn
  aliases               = var.frontend_aliases
}

module "monitoring" {
  source                   = "../monitoring"
  name_prefix              = local.name_prefix
  kms_key_arn              = module.kms.kms_key_arn
  alb_arn_suffix           = module.ecs.alb_arn_suffix
  ecs_cluster_name         = module.ecs.cluster_name
  ecs_service_name         = module.ecs.backend_service_name
  rds_instance_id          = module.rds.db_instance_id
  sqs_dlq_name             = module.messaging.dlq_name
  alert_email              = var.alert_email
  monthly_budget_limit_usd = local.is_enterprise ? "350" : "35"
  enable_cloudtrail        = true
  force_destroy            = !local.is_enterprise
}
