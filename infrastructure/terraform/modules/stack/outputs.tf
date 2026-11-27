output "cloudfront_url" { value = "https://${module.frontend.cloudfront_domain}" }
output "alb_dns_name" { value = module.ecs.alb_dns_name }
output "rds_endpoint" { value = module.rds.endpoint }
output "model_artifacts_bucket" { value = module.storage.bucket_id }
output "ecr_repositories" { value = module.ecr.repository_urls }
output "github_deploy_role_arn" { value = module.identity.github_deploy_role_arn }
