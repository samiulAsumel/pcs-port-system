# =============================================================================
# PCS Port Community System — Root Terraform Configuration
# Orchestrates all four infrastructure modules in dependency order.
#
# Deployment order (enforced by module references, not explicit depends_on):
#   1. vpc     — network foundation everything else sits on
#   2. rds     — needs vpc.db_subnet_group_name, vpc.rds_sg_id
#   3. redis   — needs vpc.private_subnet_ids, vpc.redis_sg_id
#   4. kafka   — needs vpc.vpc_id, vpc.private_subnet_ids, vpc.app_sg_id
#
# State: stored in S3 (me-south-1), locked via DynamoDB.
# Run bootstrap_state_backend.sh ONCE before the first terraform init.
# =============================================================================

terraform {
  required_version = ">= 1.9.0"

  # ── Remote state backend ──────────────────────────────────────────────────
  # S3 bucket and DynamoDB table must exist before running terraform init.
  # Create them with: infrastructure/scripts/bootstrap_state_backend.sh
  #
  # The backend block cannot use variables — bucket name is literal here.
  # Replace ACCOUNT_ID with your 12-digit AWS account number.
  backend "s3" {
    bucket         = "pcs-terraform-state-ACCOUNT_ID"   # e.g. pcs-terraform-state-123456789012
    key            = "production/terraform.tfstate"
    region         = "me-south-1"
    encrypt        = true
    dynamodb_table = "pcs-terraform-state-lock"

    # Prevent Terraform from being run by two engineers simultaneously
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.5"
    }
  }
}

# Root provider — used only for root-level resources (none currently).
# Each module defines its own provider pointing to the same region.
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "PCS-PortCommunitySystem"
      Environment = var.environment
      ManagedBy   = "Terraform"
      Owner       = "PortAuthority-IT"
    }
  }
}

# =============================================================================
# MODULE 1: VPC — Network Foundation
# All other modules depend on this one. No inputs from other modules.
# =============================================================================
module "vpc" {
  source = "./vpc"

  aws_region            = var.aws_region
  project_name          = var.project_name
  environment           = var.environment
  vpc_cidr              = var.vpc_cidr
  public_subnet_cidrs   = var.public_subnet_cidrs
  private_subnet_cidrs  = var.private_subnet_cidrs
  database_subnet_cidrs = var.database_subnet_cidrs
}

# =============================================================================
# MODULE 2: RDS PostgreSQL — Primary Database
# Requires: VPC database subnets + RDS security group from the VPC module.
# Creates: pcs_core database. pcs_audit created by init.sql post-deploy.
# =============================================================================
module "rds" {
  source = "./rds"

  aws_region   = var.aws_region
  project_name = var.project_name
  environment  = var.environment

  # Wired from VPC module outputs
  db_subnet_group_name = module.vpc.db_subnet_group_name
  rds_sg_id            = module.vpc.rds_sg_id

  # Database sizing
  db_instance_class        = var.db_instance_class
  db_master_username       = var.db_master_username
  db_allocated_storage     = var.db_allocated_storage
  db_max_allocated_storage = var.db_max_allocated_storage
}

# =============================================================================
# MODULE 3: Redis ElastiCache — Cache and Session Store
# Requires: VPC private subnets + Redis security group from the VPC module.
# =============================================================================
module "redis" {
  source = "./redis"

  aws_region   = var.aws_region
  project_name = var.project_name
  environment  = var.environment

  # Wired from VPC module outputs
  private_subnet_ids = module.vpc.private_subnet_ids
  redis_sg_id        = module.vpc.redis_sg_id

  # Cache sizing
  redis_node_type = var.redis_node_type
}

# =============================================================================
# MODULE 4: MSK Kafka — Event Streaming Backbone
# Requires: VPC ID + private subnets + app security group.
# Creates its own third broker subnet (10.0.50.0/24) and Kafka security group.
# =============================================================================
module "kafka" {
  source = "./kafka"

  aws_region   = var.aws_region
  project_name = var.project_name
  environment  = var.environment

  # Wired from VPC module outputs
  vpc_id             = module.vpc.vpc_id
  private_subnet_ids = module.vpc.private_subnet_ids
  app_sg_id          = module.vpc.app_sg_id

  # Broker sizing
  kafka_broker_instance_type = var.kafka_broker_instance_type
  kafka_broker_storage_gb    = var.kafka_broker_storage_gb
  kafka_username             = var.kafka_username
}
