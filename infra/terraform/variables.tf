variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name_prefix" {
  type    = string
  default = "ush"
}

variable "alert_email" {
  description = "Email for SNS alerts. Confirm the subscription email after apply."
  type        = string
  default     = ""
}

variable "max_concurrent_scans" {
  type    = number
  default = 4
}

variable "upload_retention_days" {
  type    = number
  default = 7
}

variable "enable_api" {
  description = "Create EC2 + ALB. Keep false while building the pipeline to save credits."
  type        = bool
  default     = false
}

variable "api_instance_type" {
  type    = string
  default = "t3.small"
}

variable "image_tag" {
  type    = string
  default = "latest"
}

variable "webhook_secret_param" {
  type    = string
  default = "/ush/webhook_secret"
}

variable "github_token_param" {
  type    = string
  default = "/ush/github_token"
}

variable "api_key_param" {
  type    = string
  default = "/ush/api_key"

  validation {
    condition     = length(var.api_key_param) > 0
    error_message = "api_key_param must name the SSM parameter; the API answers 503 without a key."
  }
}

variable "session_secret_param" {
  type    = string
  default = "/ush/session_secret"
}

variable "dashboard_password_param" {
  type    = string
  default = "/ush/dashboard_password"
}

# Each worker's own time box (docs/DECISIONS.md D16). The reaper stops tasks that overrun it.
variable "scan_timeout_seconds" {
  type = map(number)
  default = {
    sast    = 600
    pentest = 1800
  }
}
