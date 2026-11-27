variable "name_prefix" {
  type        = string
  description = "Resource naming prefix, e.g. medivora-dev or medivora-prod"
}

variable "vpc_cidr" {
  type        = string
  default     = "10.20.0.0/16"
  description = "Primary IPv4 CIDR block for the VPC"
}

variable "azs" {
  type        = list(string)
  description = "List of Availability Zones (2+ required for ALB/RDS subnets)"
}

variable "single_nat_gateway" {
  type        = bool
  default     = true
  description = "Cost-conscious demo uses single NAT Gateway; enterprise HA sets false for per-AZ NAT"
}

variable "enable_flow_logs" {
  type        = bool
  default     = true
  description = "Enable VPC Flow Logs to CloudWatch"
}

variable "kms_key_arn" {
  type        = string
  default     = null
  description = "Optional KMS key ARN for Flow Logs CloudWatch encryption"
}

variable "flow_logs_traffic_type" {
  type        = string
  default     = "REJECT"
  description = "VPC Flow Log traffic capture type (REJECT in portfolio demo, ALL in enterprise HA)"
}
