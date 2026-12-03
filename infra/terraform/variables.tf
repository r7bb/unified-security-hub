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
  description = "Create the ALB and the API and console ECS service. Keep false while building the pipeline to save credits."
  type        = bool
  default     = false
}

# One Fargate task with the API and console containers (D18). 1 vCPU and 2 GB plus the task's public
# IPv4 address is about 39.75 USD a month while running (a t3.small with its IPv4 was about 15 USD);
# keep desired_count at 1 except for a demo. 1 vCPU for A8's burst of 20 scan starts: p95 474 to 521 ms,
# from 1 to 1.5 s on 0.5 vCPU; the 300 ms target is still open (D25). Fargate needs at least 2 GB with 1 vCPU.
variable "service_cpu" {
  type    = number
  default = 1024
}

variable "service_memory" {
  type    = number
  default = 2048
}

variable "service_desired_count" {
  type    = number
  default = 1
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

# Network (docs/DECISIONS.md D15)
variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "azs" {
  type    = list(string)
  default = ["us-east-1a", "us-east-1b"]
}

variable "enable_private_workers" {
  description = "Run scan workers in a private subnet behind ECR, Logs and S3 endpoints. The interface endpoints cost about 22 USD a month if left on, so enable it for demo and test sessions only."
  type        = bool
  default     = false
}

variable "pentest_target_ports" {
  description = "Ports the pentest worker may reach in the private subnets when private (Juice Shop listens on 3000)."
  type        = list(number)
  default     = [3000]
}

variable "enable_juice_shop" {
  description = "Run our private Juice Shop practice target (D23): two small Fargate tasks, about 0.04 USD an hour."
  type        = bool
  default     = false

  validation {
    # It lives in the private subnets and pulls through the endpoints, which only exist with private workers.
    condition     = !var.enable_juice_shop || var.enable_private_workers
    error_message = "enable_juice_shop needs enable_private_workers = true."
  }
}

variable "juice_shop_backend" {
  description = "host:port the Juice Shop facade forwards to. Learner Lab denies Cloud Map, so scripts/juice_backend.sh sets this to the Juice Shop task's private IP and port 3001 after the first apply."
  type        = string
  default     = "127.0.0.1:3001"

  validation {
    condition     = can(regex("^(127\\.0\\.0\\.1|10\\.20\\.1[01]\\.([0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5])):3001$", var.juice_shop_backend))
    error_message = "juice_shop_backend must be <ip>:3001 with an IP in our private subnets (10.20.10.0/24, 10.20.11.0/24) or 127.0.0.1."
  }
}

# Extra browser origins allowed to upload to the artifacts bucket, besides the console behind the ALB.
# Local compose (deploy/compose) serves the console here and uploads to the real bucket.
variable "upload_origins" {
  type    = list(string)
  default = ["http://localhost:3000"]
  validation {
    condition     = alltrue([for o in var.upload_origins : can(regex("^https?://[^/*]+$", o))])
    error_message = "Each upload origin is a scheme and host, with no path and no wildcard."
  }
}
