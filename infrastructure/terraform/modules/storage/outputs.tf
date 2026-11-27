output "bucket_id" {
  value = aws_s3_bucket.model_artifacts.id
}

output "bucket_arn" {
  value = aws_s3_bucket.model_artifacts.arn
}

output "backup_bucket_id" {
  value = aws_s3_bucket.db_backups.id
}

output "backup_bucket_arn" {
  value = aws_s3_bucket.db_backups.arn
}
