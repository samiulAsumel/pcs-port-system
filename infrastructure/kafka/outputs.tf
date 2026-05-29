# =============================================================================
# PCS Kafka Module — Outputs
# Consumed by: FastAPI backend config, create_kafka_topics.sh script
# =============================================================================

# Primary connection string for SASL/SCRAM over TLS (port 9096)
# Use this in FastAPI producer/consumer config and in create_kafka_topics.sh
output "kafka_bootstrap_brokers" {
  description = "MSK bootstrap broker string for SASL/SCRAM over TLS (port 9096). Pass directly to confluent-kafka or aiokafka bootstrap.servers config."
  value       = aws_msk_cluster.pcs_kafka.bootstrap_brokers_sasl_scram
}

# ZooKeeper connection — used by kafka-topics.sh admin tool
output "kafka_zookeeper_connect" {
  description = "ZooKeeper connection string for Kafka admin tools (kafka-topics.sh, kafka-configs.sh). Not used by application producers/consumers."
  value       = aws_msk_cluster.pcs_kafka.zookeeper_connect_string
}

# TLS-only bootstrap (no SASL) — for internal monitoring tools that use mTLS
output "kafka_bootstrap_brokers_tls" {
  description = "MSK bootstrap broker string for TLS-only connections (port 9094). Used by monitoring and admin tools that authenticate via mTLS rather than SASL."
  value       = aws_msk_cluster.pcs_kafka.bootstrap_brokers_tls
}

output "kafka_cluster_arn" {
  description = "MSK cluster ARN. Used for IAM policy resource targeting and MSK Connect configurations."
  value       = aws_msk_cluster.pcs_kafka.arn
}

output "kafka_cluster_name" {
  description = "MSK cluster name. Used in CloudWatch metric dimensions and CLI commands."
  value       = aws_msk_cluster.pcs_kafka.cluster_name
}

output "kafka_sg_id" {
  description = "Security group ID created for the Kafka cluster. Add to the VPC module outputs if other modules need to reference it."
  value       = aws_security_group.kafka_sg.id
}

output "kafka_scram_secret_arn" {
  description = "Secrets Manager ARN for SASL/SCRAM credentials. FastAPI retrieves username and password at startup via GetSecretValue."
  value       = aws_secretsmanager_secret.kafka_scram_secret.arn
}

output "kafka_scram_secret_name" {
  description = "Secrets Manager secret name for CLI retrieval. Must start with 'AmazonMSK_' — AWS requirement for MSK SCRAM integration."
  value       = aws_secretsmanager_secret.kafka_scram_secret.name
}

output "kafka_third_broker_subnet_id" {
  description = "ID of the third Kafka broker subnet (10.0.50.0/24 in me-south-1a). Created by this module to work around Bahrain's 2-AZ constraint."
  value       = aws_subnet.kafka_subnet_c.id
}

output "kafka_current_version" {
  description = "Current MSK cluster version token. Required when updating the cluster configuration via Terraform."
  value       = aws_msk_cluster.pcs_kafka.current_version
}
