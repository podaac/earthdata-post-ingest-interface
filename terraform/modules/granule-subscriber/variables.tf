variable "service_name" {
  description = "Unique service name, e.g. cloud-optimized-dataset. Used as queue name prefix."
  type        = string
}

variable "topic_arn" {
  description = "ARN of the SNS topic on which granule CNM notifications are published."
  type        = string
}

variable "priorities" {
  description = "Priorities this service wants a queue for (one queue + DLQ each)."
  type        = list(string)
  default     = ["high", "normal"]

  validation {
    condition     = alltrue([for p in var.priorities : contains(["high", "normal", "low"], p)])
    error_message = "Priorities must be among: high, normal, low."
  }
}

variable "collections" {
  description = "Collections to receive. Empty list = all collections."
  type        = list(string)
  default     = []
}

variable "event_types" {
  description = "Event types to receive (created, updated, deleted)."
  type        = list(string)
  default     = ["created", "updated", "deleted"]
}

variable "visibility_timeout_seconds" {
  description = "Must exceed the observer's worst-case processing time."
  type        = number
  default     = 300
}

variable "max_receive_count" {
  description = "Deliveries attempted before a message goes to the DLQ."
  type        = number
  default     = 3
}

variable "dlq_retention_seconds" {
  type    = number
  default = 1209600 # 14 days
}

variable "alarm_topic_arns" {
  description = "SNS topics notified when a DLQ is non-empty. Empty = no alarm."
  type        = list(string)
  default     = []
}

variable "tags" {
  type    = map(string)
  default = {}
}
