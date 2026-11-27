variable "name_prefix" {
  type = string
}

variable "kms_key_arn" {
  type = string
}

variable "alb_arn_suffix" {
  type = string
}

variable "ecs_cluster_name" {
  type = string
}

variable "ecs_service_name" {
  type = string
}

variable "rds_instance_id" {
  type = string
}

variable "sqs_dlq_name" {
  type = string
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "monthly_budget_limit_usd" {
  type    = string
  default = "35"
}

variable "enable_cloudtrail" {
  type    = bool
  default = false
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "api_5xx_error_rate_threshold_pct" {
  type    = number
  default = 1.0
}

variable "api_latency_p95_threshold_seconds" {
  type    = number
  default = 0.3
}

variable "ecs_utilization_threshold_pct" {
  type    = number
  default = 80
}

variable "rds_free_storage_min_bytes" {
  type    = number
  default = 5368709120
}

variable "rds_cpu_threshold_pct" {
  type    = number
  default = 85
}
