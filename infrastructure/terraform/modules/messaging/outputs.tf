output "queue_url" {
  value = aws_sqs_queue.outbox.url
}

output "queue_arn" {
  value = aws_sqs_queue.outbox.arn
}

output "dlq_arn" {
  value = aws_sqs_queue.outbox_dlq.arn
}

output "dlq_name" {
  value = aws_sqs_queue.outbox_dlq.name
}
