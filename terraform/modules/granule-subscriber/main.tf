locals {
  priorities = toset(var.priorities)

  # SNS filter policy on message attributes (default scope). Attributes are
  # published by the ingest side: collection, event_type, priority.
  filter_policy = { for p in local.priorities : p => merge(
    {
      priority   = [p]
      event_type = var.event_types
    },
    length(var.collections) > 0 ? { collection = var.collections } : {}
  ) }
}

resource "aws_sqs_queue" "dlq" {
  for_each                  = local.priorities
  name                      = "${var.service_name}-${each.key}-dlq"
  message_retention_seconds = var.dlq_retention_seconds
  sqs_managed_sse_enabled   = true
  tags                      = var.tags
}

resource "aws_sqs_queue" "this" {
  for_each                   = local.priorities
  name                       = "${var.service_name}-${each.key}"
  visibility_timeout_seconds = var.visibility_timeout_seconds
  sqs_managed_sse_enabled    = true
  tags                       = var.tags

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = var.max_receive_count
  })
}

# Only our topic may send to our queues.
data "aws_iam_policy_document" "queue" {
  for_each = local.priorities

  statement {
    sid       = "AllowTopicToSend"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.this[each.key].arn]

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [var.topic_arn]
    }
  }
}

resource "aws_sqs_queue_policy" "this" {
  for_each  = local.priorities
  queue_url = aws_sqs_queue.this[each.key].id
  policy    = data.aws_iam_policy_document.queue[each.key].json
}

resource "aws_sns_topic_subscription" "this" {
  for_each  = local.priorities
  topic_arn = var.topic_arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.this[each.key].arn

  # Keep the SNS envelope: the Python library's parse_sqs_body() reads the
  # message attributes (event_type, ...) from it.
  raw_message_delivery = false
  filter_policy        = jsonencode(local.filter_policy[each.key])
  filter_policy_scope  = "MessageAttributes"

  depends_on = [aws_sqs_queue_policy.this]
}

# Permissions to attach to the role running the service's worker.
data "aws_iam_policy_document" "consumer" {
  statement {
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:ChangeMessageVisibility",
      "sqs:GetQueueAttributes",
    ]
    resources = [for q in aws_sqs_queue.this : q.arn]
  }
}

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  for_each            = length(var.alarm_topic_arns) > 0 ? local.priorities : toset([])
  alarm_name          = "${var.service_name}-${each.key}-dlq-not-empty"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq[each.key].name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_topic_arns
  tags                = var.tags
}
