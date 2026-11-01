locals {
  name_prefix   = "${var.project_name}-${var.environment}"
  custom_domain = var.domain_name != ""
  origin_domain = local.custom_domain ? "origin.${var.domain_name}" : ""

  tags = merge(
    {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "terraform"
      Application = "BuildPilot"
    },
    var.extra_tags,
  )

  azs = slice(data.aws_availability_zones.available.names, 0, var.az_count)
}

variable "project_name" {
  description = "Short project identifier used in resource names."
  type        = string
  default     = "buildpilot"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}$", var.project_name))
    error_message = "project_name must be lowercase letters, numbers and dashes (3-21 chars)."
  }
}

variable "environment" {
  description = "Deployment environment. Only staging and production are supported."
  type        = string

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production."
  }
}

variable "aws_region" {
  description = "AWS region for all resources except the CloudFront certificate."
  type        = string
  default     = "eu-west-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "az_count" {
  description = "Number of availability zones to use (2 recommended)."
  type        = number
  default     = 2

  validation {
    condition     = var.az_count >= 2 && var.az_count <= 3
    error_message = "az_count must be 2 or 3."
  }
}

variable "nat_gateway_count" {
  description = "Number of NAT gateways (1 for staging cost, 2 for production AZ resilience)."
  type        = number
  default     = 1

  validation {
    condition     = var.nat_gateway_count == 1 || var.nat_gateway_count == 2
    error_message = "nat_gateway_count must be 1 (staging) or 2 (production)."
  }
}

variable "app_image_tag" {
  description = "Container image tag to deploy (git SHA recommended). Image lives in the created ECR repository."
  type        = string
  default     = "latest"
}

variable "app_cpu" {
  description = "Fargate task CPU units."
  type        = number
  default     = 512
}

variable "app_memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 1024
}

variable "app_desired_count" {
  description = "Number of running application tasks."
  type        = number
  default     = 2
}

variable "app_min_count" {
  description = "Minimum task count for application autoscaling."
  type        = number
  default     = 1
}

variable "app_max_count" {
  description = "Maximum task count for application autoscaling."
  type        = number
  default     = 4
}

variable "rds_instance_class" {
  description = "RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "rds_allocated_storage" {
  description = "Initial RDS storage in GiB."
  type        = number
  default     = 20
}

variable "rds_max_allocated_storage" {
  description = "Storage autoscaling ceiling in GiB."
  type        = number
  default     = 100
}

variable "rds_multi_az" {
  description = "Enable a standby RDS instance (recommended for production)."
  type        = bool
  default     = false
}

variable "rds_deletion_protection" {
  description = "Protect the database from accidental deletion."
  type        = bool
  default     = true
}

variable "rds_backup_retention_days" {
  description = "Automated backup retention window."
  type        = number
  default     = 7
}

variable "log_retention_days" {
  description = "CloudWatch log retention for the application."
  type        = number
  default     = 30
}

variable "domain_name" {
  description = "Custom hostname for the app, e.g. app.buildpilot.com. Leave empty to use the CloudFront domain."
  type        = string
  default     = ""
}

variable "hosted_zone_name" {
  description = "Route 53 public hosted zone name used when domain_name is set, e.g. buildpilot.com."
  type        = string
  default     = ""
}

variable "alert_email" {
  description = "Email address for budget and alarm notifications. Leave empty to skip subscriptions."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly AWS budget in USD used for billing alerts."
  type        = number
  default     = 150
}

variable "cloudfront_price_class" {
  description = "CloudFront price class (PriceClass_100 is the cheapest: US, Canada, Europe)."
  type        = string
  default     = "PriceClass_100"

  validation {
    condition     = contains(["PriceClass_100", "PriceClass_200", "PriceClass_All"], var.cloudfront_price_class)
    error_message = "cloudfront_price_class must be PriceClass_100, PriceClass_200 or PriceClass_All."
  }
}

variable "enable_container_insights" {
  description = "Enable ECS Container Insights (adds CloudWatch cost)."
  type        = bool
  default     = false
}

variable "extra_tags" {
  description = "Additional tags applied to every resource."
  type        = map(string)
  default     = {}
}
