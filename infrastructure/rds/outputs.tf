# =============================================================================
# PCS RDS Module — Outputs
# Consumed by: FastAPI backend config, ElastiCache module, MSK module
# =============================================================================

output "rds_endpoint" {
  description = "RDS writer endpoint hostname. Use this in FastAPI DATABASE_URL. Never use the read replica endpoint for writes."
  value       = aws_db_instance.pcs_postgres.endpoint
}

output "rds_port" {
  description = "PostgreSQL port (5432). Used in FastAPI connection string construction."
  value       = aws_db_instance.pcs_postgres.port
}

output "rds_identifier" {
  description = "RDS instance identifier. Used in CloudWatch dashboard queries and CLI commands."
  value       = aws_db_instance.pcs_postgres.identifier
}

output "rds_arn" {
  description = "RDS instance ARN. Used for IAM policy resource targeting and tagging."
  value       = aws_db_instance.pcs_postgres.arn
}

output "secret_arn" {
  description = "ARN of the Secrets Manager secret holding master credentials. FastAPI app servers call GetSecretValue with this ARN at startup."
  value       = aws_db_instance.pcs_postgres.master_user_secret[0].secret_arn
}

output "secret_id" {
  description = "Secrets Manager secret ID (short name). Alternative to ARN for CLI retrieval."
  value       = aws_db_instance.pcs_postgres.master_user_secret[0].secret_arn
}

output "db_name" {
  description = "Initial database name (pcs_core). Connect to this database to run init.sql."
  value       = aws_db_instance.pcs_postgres.db_name
}

output "db_master_username" {
  description = "Master username for running init.sql. Application code must use pcs_app (limited) user instead."
  value       = aws_db_instance.pcs_postgres.username
  sensitive   = true
}

output "parameter_group_name" {
  description = "Name of the custom parameter group applied to this instance."
  value       = aws_db_parameter_group.pcs_pg16.name
}

output "rds_resource_id" {
  description = "RDS resource ID (not the instance ID). Used for IAM database authentication policies."
  value       = aws_db_instance.pcs_postgres.resource_id
}

# --- Convenience output: full connection string template ------------------
output "connection_string_template" {
  description = "PostgreSQL connection string template. Replace <PASSWORD> with value from Secrets Manager."
  value       = "postgresql://${aws_db_instance.pcs_postgres.username}:<PASSWORD>@${aws_db_instance.pcs_postgres.endpoint}/${aws_db_instance.pcs_postgres.db_name}"
  sensitive   = true
}
