# =============================================================================
# PCS Redis Module — Input Variables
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

variable "private_subnet_ids" {
  description = "Private subnet IDs from VPC module (module.vpc.private_subnet_ids). Redis nodes placed here, co-located with app servers for minimum latency."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) == 2
    error_message = "Exactly 2 private subnet IDs required — one per Availability Zone for Multi-AZ."
  }
}

variable "redis_sg_id" {
  description = "Security group ID for Redis from VPC module (module.vpc.redis_sg_id). Allows port 6379 from app_sg only."
  type        = string
}

# --- Cache configuration --------------------------------------------------

variable "redis_node_type" {
  description = "ElastiCache node type. cache.t3.medium (3.09 GB) is the production baseline for PCS. Upgrade to cache.r6g.large (13.07 GB) when vessel call volume exceeds ~1,000/day."
  type        = string
  default     = "cache.t3.medium"

  validation {
    condition     = can(regex("^cache\\.", var.redis_node_type))
    error_message = "Node type must start with 'cache.' (e.g. cache.t3.medium, cache.r6g.large)."
  }
}
