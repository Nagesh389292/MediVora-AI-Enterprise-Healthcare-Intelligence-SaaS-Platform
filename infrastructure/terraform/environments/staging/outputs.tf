output "cloudfront_url" { value = module.stack.cloudfront_url }
output "alb_dns_name" { value = module.stack.alb_dns_name }
output "rds_endpoint" { value = module.stack.rds_endpoint }
output "model_artifacts_bucket" { value = module.stack.model_artifacts_bucket }
output "ecr_repositories" { value = module.stack.ecr_repositories }
