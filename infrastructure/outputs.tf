# =============================================================================
# PCS Infrastructure Root — Aggregated Outputs
#
# These are the values consumed by:
#   - FastAPI backend (via make output → backend/config/infra_output.json)
#   - Kubernetes manifests (Week 8)
#   - Monitoring dashboards (Week 9)
#   - Developer onboarding docs
#
# Run: terraform output -json  (human-readable)
#      make output              (writes to backend/config/infra_output.json)
# =============================================================================

# ── Network ────────────────────────────────────────────────────────────────

output "vpc_id" {
  description = "VPC ID. Referenced in all future modules (ALB, EKS, MSK Connect)."
  value       = module.vpc.vpc_id
}

output "private_subnet_ids" {
  description = "Private subnet IDs for app servers. Used by EKS node group in Week 8."
  value       = module.vpc.private_subnet_ids
}

output "public_subnet_ids" {
  description = "Public subnet IDs for the Application Load Balancer."
  value       = module.vpc.public_subnet_ids
}

output "nat_gateway_public_ip" {
  description = "NAT Gateway public IP. Whitelist this with ZATCA customs API and AIS feed providers BEFORE deploying the FastAPI backend."
  value       = module.vpc.nat_gateway_public_ip
}

# ── Security Groups ─────────────────────────────────────────────────────────

output "alb_sg_id" {
  description = "ALB security group ID. Attach to the Application Load Balancer in Week 8."
  value       = module.vpc.alb_sg_id
}

output "app_sg_id" {
  description = "App server security group ID. Attach to EKS nodes / EC2 instances."
  value       = module.vpc.app_sg_id
}

output "rds_sg_id" {
  description = "RDS security group ID. Allows port 5432 from app servers only."
  value       = module.vpc.rds_sg_id
}

output "redis_sg_id" {
  description = "Redis security group ID. Allows port 6379 from app servers only."
  value       = module.vpc.redis_sg_id
}

output "kafka_sg_id" {
  description = "Kafka security group ID. Created by the Kafka module."
  value       = module.kafka.kafka_sg_id
}

# ── Database ────────────────────────────────────────────────────────────────

output "rds_endpoint" {
  description = "PostgreSQL writer endpoint. Use in FastAPI DATABASE_URL environment variable."
  value       = module.rds.rds_endpoint
}

output "rds_port" {
  description = "PostgreSQL port (5432)."
  value       = module.rds.rds_port
}

output "rds_secret_arn" {
  description = "Secrets Manager ARN for the RDS master credentials. FastAPI retrieves this on startup."
  value       = module.rds.secret_arn
  sensitive   = true
}

output "rds_database_name" {
  description = "Initial PostgreSQL database name (pcs_core). The pcs_audit database is created by init.sql."
  value       = module.rds.db_name
}

# ── Redis ────────────────────────────────────────────────────────────────────

output "redis_endpoint" {
  description = "Redis primary endpoint for write operations. Use in FastAPI REDIS_URL."
  value       = module.redis.redis_endpoint
}

output "redis_reader_endpoint" {
  description = "Redis reader endpoint for GET commands. Offloads primary during heavy read periods."
  value       = module.redis.redis_reader_endpoint
}

output "redis_port" {
  description = "Redis port (6379)."
  value       = module.redis.redis_port
}

output "redis_auth_token_secret_arn" {
  description = "Secrets Manager ARN for the Redis AUTH token."
  value       = module.redis.redis_auth_token_secret_arn
  sensitive   = true
}

# ── Kafka ────────────────────────────────────────────────────────────────────

output "kafka_bootstrap_brokers" {
  description = "MSK SASL/SCRAM bootstrap brokers (port 9096). Pass to FastAPI KAFKA_BOOTSTRAP_SERVERS."
  value       = module.kafka.kafka_bootstrap_brokers
}

output "kafka_zookeeper_connect" {
  description = "ZooKeeper connection string. Used by create_kafka_topics.sh and admin tools."
  value       = module.kafka.kafka_zookeeper_connect
}

output "kafka_scram_secret_arn" {
  description = "Secrets Manager ARN for Kafka SASL/SCRAM credentials."
  value       = module.kafka.kafka_scram_secret_arn
  sensitive   = true
}

output "kafka_cluster_arn" {
  description = "MSK cluster ARN. Used for IAM policies and MSK Connect."
  value       = module.kafka.kafka_cluster_arn
}

# ── Summary block (non-sensitive — safe to print in CI logs) ────────────────

output "deployment_summary" {
  description = "Human-readable summary of all deployed endpoint hostnames. Safe to log in CI — no passwords or secrets."
  value = {
    region              = var.aws_region
    environment         = var.environment
    rds_host            = split(":", module.rds.rds_endpoint)[0]
    redis_primary_host  = module.redis.redis_endpoint
    redis_reader_host   = module.redis.redis_reader_endpoint
    nat_ip_for_whitelist = module.vpc.nat_gateway_public_ip
  }
}
