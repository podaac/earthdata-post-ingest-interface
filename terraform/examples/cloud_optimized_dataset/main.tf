# Illustration: everything a new service has to declare.
variable "granule_topic_arn" {
  type = string
}

module "subscriber" {
  source = "../../modules/granule-subscriber"

  service_name = "cloud-optimized-dataset"
  topic_arn    = var.granule_topic_arn
  priorities   = ["high", "normal"]
  collections  = ["MUR-JPL-L4-GLOB-v4.1"]

  visibility_timeout_seconds = 600
}

output "queue_urls" {
  value = module.subscriber.queue_urls
}
