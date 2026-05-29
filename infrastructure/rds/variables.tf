# =============================================================================
# PCS RDS Module — Input Variables
# =============================================================================

variable "aws_region" {
  description = "AWS region. Must match the VPC module region."
  type        = string
  default     = "me-south-1"
}

variable "project_name" {
  description = "Short prefix for all resource names."
  type        = string
  default     = "pcs"
}

variable "environment" {
  description = "Deployment environment — stamped on all resource tags."
  type        = string
  default     = "production"

  validation {
    condition     = contains(["production", "staging", "development"], var.environment)
    error_message = "Must be one of: production, staging, development."
  }
}

# --- Passed in from VPC module outputs ------------------------------------

variable "db_subnet_group_name" {
  description = "RDS DB subnet group name from the VPC module (module.vpc.db_subnet_group_name)."
  type        = string
}

variable "rds_sg_id" {
  description = "Security group ID for RDS from the VPC module (module.vpc.rds_sg_id). Allows only app_sg on port 5432."
  type        = string
}

# --- Database configuration -----------------------------------------------

variable "db_instance_class" {
  description = "RDS instance class. db.t3.large (2 vCPU, 8 GB RAM) is the production baseline."
  type        = string
  default     = "db.t3.large"

  validation {
    condition     = can(regex("^db\\.", var.db_instance_class))
    error_message = "Instance class must start with 'db.' (e.g. db.t3.large, db.r6g.xlarge)."
  }
}

variable "db_master_username" {
  description = "Master database username. Password is managed by RDS via AWS Secrets Manager — not set here."
  type        = string
  default     = "pcs_admin"

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{2,15}$", var.db_master_username))
    error_message = "Username must start with a letter, be 3–16 chars, and contain only letters, digits, and underscores."
  }
}

variable "db_allocated_storage" {
  description = "Initial storage allocation in GB. 100 GB baseline covers ~2 years of port operational data."
  type        = number
  default     = 100

  validation {
    condition     = var.db_allocated_storage >= 20 && var.db_allocated_storage <= 500
    error_message = "Allocated storage must be between 20 and 500 GB."
  }
}

variable "db_max_allocated_storage" {
  description = "Maximum storage autoscaling ceiling in GB. RDS scales up automatically when usage hits 10% of allocated."
  type        = number
  default     = 500

  validation {
    condition     = var.db_max_allocated_storage >= var.db_allocated_storage
    error_message = "Max allocated storage must be >= allocated_storage."
  }
}
