output "queue_urls" {
  description = "Map priority => queue URL. Pass to the worker (env vars / config)."
  value       = { for k, q in aws_sqs_queue.this : k => q.url }
}

output "queue_arns" {
  value = { for k, q in aws_sqs_queue.this : k => q.arn }
}

output "dlq_urls" {
  value = { for k, q in aws_sqs_queue.dlq : k => q.url }
}

output "consumer_policy_json" {
  description = "IAM policy document (JSON) to attach to the worker's role."
  value       = data.aws_iam_policy_document.consumer.json
}
