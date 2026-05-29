# =============================================================================
# PCS Port Community System — VPC Module Variables
# =============================================================================

variable "aws_region" {
  description = "AWS region for PCS deployment. me-south-1 (Bahrain) satisfies Saudi data residency requirements."
  type        = string
  default     = "me-south-1"
}

variable "project_name" {
  description = "Short name prefix applied to all resource names for easy identification in AWS Console."
  type        = string
  default     = "pcs"
}

variable "environment" {
  description = "Deployment environment. Injected into all resource tags."
  type        = string
  default     = "production"

  validation {
    condition     = contains(["production", "staging", "development"], var.environment)
    error_message = "Environment must be one of: production, staging, development."
  }
}

variable "vpc_cidr" {
  description = "CIDR block for the PCS VPC. /16 gives 65,536 IPs — sufficient for all port services."
  type        = string
  default     = "10.0.0.0/16"

  validation {
    condition     = can(cidrhost(var.vpc_cidr, 0))
    error_message = "VPC CIDR must be a valid IPv4 CIDR block."
  }
}

variable "public_subnet_cidrs" {
  description = "CIDR blocks for public subnets (AZ-A, AZ-B). These host the Application Load Balancer."
  type        = list(string)
  default     = ["10.0.1.0/24", "10.0.2.0/24"]

  validation {
    condition     = length(var.public_subnet_cidrs) == 2
    error_message = "Exactly 2 public subnet CIDRs required (one per Availability Zone)."
  }
}

variable "private_subnet_cidrs" {
  description = "CIDR blocks for private subnets (AZ-A, AZ-B). These host FastAPI application servers."
  type        = list(string)
  default     = ["10.0.10.0/24", "10.0.20.0/24"]

  validation {
    condition     = length(var.private_subnet_cidrs) == 2
    error_message = "Exactly 2 private subnet CIDRs required (one per Availability Zone)."
  }
}

variable "database_subnet_cidrs" {
  description = "CIDR blocks for database subnets (AZ-A, AZ-B). These host RDS PostgreSQL Multi-AZ."
  type        = list(string)
  default     = ["10.0.30.0/24", "10.0.40.0/24"]

  validation {
    condition     = length(var.database_subnet_cidrs) == 2
    error_message = "Exactly 2 database subnet CIDRs required (one per Availability Zone)."
  }
}
