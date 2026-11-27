variable "name_prefix" {
  type = string
}

variable "kms_key_arn" {
  type = string
}

variable "image_tag_mutability" {
  type    = string
  default = "IMMUTABLE"
}
