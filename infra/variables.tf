variable "project" {
  description = "Name prefix for every resource"
  type        = string
  default     = "shopease"
}

variable "region" {
  description = "AWS region"
  type        = string
  default     = "ap-south-1"
}

variable "local_endpoint" {
  description = "Set to the Moto server URL (http://localhost:5000) to deploy to the local simulator; empty = real AWS"
  type        = string
  default     = ""
}

variable "alarm_email" {
  description = "Email that receives CloudWatch alarm notifications (optional)"
  type        = string
  default     = ""
}

variable "log_retention_days" {
  description = "How long Lambda logs are kept"
  type        = number
  default     = 14
}
