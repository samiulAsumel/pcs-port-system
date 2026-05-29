# =============================================================================
# PCS Kafka Module — Input Variables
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

variable "vpc_id" {
  description = "VPC ID from VPC module (module.vpc.vpc_id). Required to create the third Kafka broker subnet and the Kafka security group."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnet IDs from VPC module (module.vpc.private_subnet_ids). First two broker nodes are placed in these. A third subnet (10.0.50.0/24) is created by this module for broker 3 — required because me-south-1 has only 2 AZs."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) == 2
    error_message = "Exactly 2 private subnet IDs required (one per AZ)."
  }
}

variable "app_sg_id" {
  description = "Security group ID for FastAPI app servers (module.vpc.app_sg_id). Kafka ingress rules allow 9096 and 9094 only from this SG."
  type        = string
}

# --- Kafka cluster configuration ------------------------------------------

variable "kafka_broker_instance_type" {
  description = "MSK broker instance type. kafka.m5.large (2 vCPU, 8 GB RAM) handles PCS event throughput at launch. Upgrade to kafka.m5.xlarge when broker CPU alarm fires consistently."
  type        = string
  default     = "kafka.m5.large"

  validation {
    condition     = can(regex("^kafka\\.", var.kafka_broker_instance_type))
    error_message = "Instance type must start with 'kafka.' (e.g. kafka.m5.large, kafka.m5.xlarge)."
  }
}

variable "kafka_broker_storage_gb" {
  description = "EBS storage per broker in GB. Total cluster storage = this value × 3 brokers. 100 GB per broker = 300 GB total, enough for ~6 months of PCS event volume at current estimates."
  type        = number
  default     = 100

  validation {
    condition     = var.kafka_broker_storage_gb >= 100 && var.kafka_broker_storage_gb <= 16384
    error_message = "Broker storage must be between 100 and 16384 GB."
  }
}

variable "kafka_username" {
  description = "SASL/SCRAM username for Kafka producers and consumers. Password is generated randomly and stored in Secrets Manager."
  type        = string
  default     = "pcs_kafka_user"

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{2,30}$", var.kafka_username))
    error_message = "Username must start with a letter and contain only letters, digits, and underscores (3–31 chars)."
  }
}
