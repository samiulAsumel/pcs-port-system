# =============================================================================
# PCS Redis Module — Outputs
# Consumed by: FastAPI backend config, Week 3 application module
# =============================================================================

output "redis_endpoint" {
  description = "Redis primary endpoint for write operations (vessel position updates, session creation). Use this for all SET, DEL, and EXPIRE commands in FastAPI."
  value       = aws_elasticache_replication_group.pcs_redis.primary_endpoint_address
}

output "redis_reader_endpoint" {
  description = "Redis reader endpoint — load-balances reads across primary and replica. Use this for GET commands (vessel lookups, container status reads) to offload the primary."
  value       = aws_elasticache_replication_group.pcs_redis.reader_endpoint_address
}

output "redis_port" {
  description = "Redis port (6379). Used when constructing the Redis URL in FastAPI settings."
  value       = aws_elasticache_replication_group.pcs_redis.port
}

output "redis_auth_token_secret_arn" {
  description = "Secrets Manager ARN for the Redis AUTH token. FastAPI retrieves this at startup via GetSecretValue, parses the JSON, and passes auth_token to the Redis client."
  value       = aws_secretsmanager_secret.redis_auth_token.arn
}

output "redis_auth_token_secret_id" {
  description = "Secrets Manager secret name for CLI retrieval: aws secretsmanager get-secret-value --secret-id <this_value>"
  value       = aws_secretsmanager_secret.redis_auth_token.name
}

output "redis_replication_group_id" {
  description = "ElastiCache replication group ID. Used in CloudWatch dashboard queries and CLI commands."
  value       = aws_elasticache_replication_group.pcs_redis.id
}

output "redis_arn" {
  description = "ElastiCache replication group ARN. Used for IAM policy resource targeting."
  value       = aws_elasticache_replication_group.pcs_redis.arn
}

output "parameter_group_name" {
  description = "Name of the custom Redis parameter group applied to this cluster."
  value       = aws_elasticache_parameter_group.pcs_redis7.name
}

# --- Convenience: full Redis URL template ---------------------------------
output "redis_url_template" {
  description = "Redis connection URL template for FastAPI. Replace <AUTH_TOKEN> with value from Secrets Manager. Use rediss:// (with double-s) for TLS."
  value       = "rediss://:<AUTH_TOKEN>@${aws_elasticache_replication_group.pcs_redis.primary_endpoint_address}:6379/0"
  sensitive   = true
}
