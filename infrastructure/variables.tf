# =============================================================================
# PCS Infrastructure Root — Variable Definitions
# Values are set in terraform.tfvars. Validation blocks catch misconfiguration
# before any AWS API calls are made.
# =============================================================================

# ── Global ─────────────────────────────────────────────────────────────────

variable "aws_region" {
  description = "AWS region for the entire PCS stack. me-south-1 (Bahrain) satisfies Saudi PDPL data residency."
  type        = string
  default     = "me-south-1"
}

variable "project_name" {
  description = "Short prefix stamped on all resource names. Keep lowercase and under 8 chars to avoid naming limits on some AWS services (e.g. RDS parameter groups)."
  type        = string
  default     = "pcs"
}

variable "environment" {
  description = "Deployment environment. Controls resource tagging and naming."
  type        = string
  default     = "production"

  validation {
    condition     = contains(["production", "staging", "development"], var.environment)
    error_message = "Must be one of: production, staging, development."
  }
}

# ── VPC ────────────────────────────────────────────────────────────────────

variable "vpc_cidr" {
  description = "CIDR block for the PCS VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "public_subnet_cidrs" {
  description = "Two public subnet CIDRs (one per AZ). Application Load Balancer is placed here."
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24"]

  validation {
    condition     = length(var.public_subnet_cidrs) == 2
    error_message = "Exactly 2 public subnet CIDRs required."
  }
}

variable "private_subnet_cidrs" {
  description = "Two private subnet CIDRs (one per AZ). FastAPI app servers and Redis nodes placed here."
  type        = list(string)
  default     = ["10.0.10.0/24", "10.0.20.0/24"]

  validation {
    condition     = length(var.private_subnet_cidrs) == 2
    error_message = "Exactly 2 private subnet CIDRs required."
  }
}

variable "database_subnet_cidrs" {
  description = "Two database subnet CIDRs (one per AZ). RDS PostgreSQL Multi-AZ placed here. No internet route."
  type        = list(string)
  default     = ["10.0.30.0/24", "10.0.40.0/24"]

  validation {
    condition     = length(var.database_subnet_cidrs) == 2
    error_message = "Exactly 2 database subnet CIDRs required."
  }
}

# ── RDS ────────────────────────────────────────────────────────────────────

variable "db_instance_class" {
  description = "RDS instance class. db.t3.large (2 vCPU, 8 GB) is the production baseline."
  type        = string
  default     = "db.t3.large"
}

variable "db_master_username" {
  description = "PostgreSQL master username. Password is managed by RDS via Secrets Manager."
  type        = string
  default     = "pcs_admin"
}

variable "db_allocated_storage" {
  description = "Initial RDS storage in GB."
  type        = number
  default     = 100
}

variable "db_max_allocated_storage" {
  description = "RDS storage autoscaling ceiling in GB."
  type        = number
  default     = 500
}

# ── Redis ───────────────────────────────────────────────────────────────────

variable "redis_node_type" {
  description = "ElastiCache node type. cache.t3.medium (3.09 GB) for production baseline."
  type        = string
  default     = "cache.t3.medium"
}

# ── Kafka ───────────────────────────────────────────────────────────────────

variable "kafka_broker_instance_type" {
  description = "MSK broker instance type. kafka.m5.large (2 vCPU, 8 GB) for production baseline."
  type        = string
  default     = "kafka.m5.large"
}

variable "kafka_broker_storage_gb" {
  description = "EBS storage per MSK broker in GB. Total cluster storage = this × 3."
  type        = number
  default     = 100
}

variable "kafka_username" {
  description = "SASL/SCRAM username for Kafka producers and consumers."
  type        = string
  default     = "pcs_kafka_user"
}
