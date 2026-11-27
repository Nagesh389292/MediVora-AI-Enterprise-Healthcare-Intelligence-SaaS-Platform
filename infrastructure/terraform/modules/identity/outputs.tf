output "oidc_issuer_url" {
  value = var.enable_cognito ? "https://cognito-idp.${data.aws_region.current.name}.amazonaws.com/${aws_cognito_user_pool.this[0].id}" : var.external_oidc_issuer
}

output "jwks_url" {
  value = var.enable_cognito ? "https://cognito-idp.${data.aws_region.current.name}.amazonaws.com/${aws_cognito_user_pool.this[0].id}/.well-known/jwks.json" : (var.external_oidc_issuer != "" ? "${trimsuffix(var.external_oidc_issuer, "/")}/.well-known/jwks.json" : "")
}

output "github_deploy_role_arn" {
  value       = var.enable_github_oidc ? aws_iam_role.github_actions_deploy[0].arn : ""
  description = "IAM Role ARN assumed via keyless OIDC by GitHub Actions release/deploy workflows."
}

output "github_oidc_provider_arn" {
  value       = var.enable_github_oidc ? aws_iam_openid_connect_provider.github_actions[0].arn : ""
  description = "AWS IAM OIDC Provider ARN for token.actions.githubusercontent.com."
}
