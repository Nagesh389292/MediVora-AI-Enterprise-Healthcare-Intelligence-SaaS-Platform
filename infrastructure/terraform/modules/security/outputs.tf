output "alb_sg_id" {
  value = aws_security_group.alb.id
}

output "ecs_sg_id" {
  value = aws_security_group.ecs.id
}

output "rds_sg_id" {
  value = aws_security_group.rds.id
}

output "ecs_execution_role_arn" {
  value = aws_iam_role.ecs_execution.arn
}

output "ecs_task_role_arn" {
  value = aws_iam_role.ecs_task.arn
}

output "ecs_task_role_id" {
  value = aws_iam_role.ecs_task.id
}

output "app_runtime_secret_arn" {
  value = aws_secretsmanager_secret.app_runtime.arn
}

output "migration_secret_arn" {
  value = aws_secretsmanager_secret.migration_deployer.arn
}

output "waf_acl_arn" {
  value = var.enable_waf ? aws_wafv2_web_acl.this[0].arn : null
}
