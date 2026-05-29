# =============================================================================
# PCS Port Community System — Amazon MSK (Kafka 3.6.0) Infrastructure
# Region: me-south-1 (Bahrain) — 2 AZs available
#
# Topology: 3 brokers across 2 AZs
#   Broker 1 → me-south-1a (private subnet)
#   Broker 2 → me-south-1b (private subnet)
#   Broker 3 → me-south-1a (dedicated Kafka subnet — created here)
#
# Why 3 brokers in 2 AZs: replication factor 3 with min.insync.replicas=2
# means the cluster tolerates one broker failure while still accepting writes.
# A 2-broker setup would halt writes the moment one broker failed.
#
# Event backbone for: vessel arrivals, cargo manifests, customs declarations,
# container releases, gate events, and system-wide alerts.
# =============================================================================

terraform {
  required_version = ">= 1.5.0"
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

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = local.common_tags
  }
}

locals {
  common_tags = {
    Project     = "PCS-PortCommunitySystem"
    Environment = var.environment
    ManagedBy   = "Terraform"
    Owner       = "PortAuthority-IT"
  }
}

# =============================================================================
# THIRD BROKER SUBNET — me-south-1a (dedicated for Kafka broker 3)
#
# me-south-1 (Bahrain) has only 2 AZs. MSK requires one subnet per broker node,
# and subnet IDs must be unique — you cannot pass the same ID twice.
# Solution: create a dedicated third subnet in AZ-A at 10.0.50.0/24.
#
# This subnet uses the same private route table as the other private subnets
# (outbound via NAT Gateway, no direct internet access).
# =============================================================================
resource "aws_subnet" "kafka_subnet_c" {
  vpc_id            = var.vpc_id
  cidr_block        = "10.0.50.0/24"
  availability_zone = "${var.aws_region}a"

  tags = {
    Name = "${var.project_name}-kafka-subnet-c"
    Tier = "private"
    Note = "Dedicated subnet for Kafka broker 3 — required because me-south-1 has only 2 AZs"
  }
}

# Look up the private route table by name tag so this module is self-contained
data "aws_route_table" "private" {
  filter {
    name   = "tag:Name"
    values = ["${var.project_name}-private-rt"]
  }
}

resource "aws_route_table_association" "kafka_subnet_c_assoc" {
  subnet_id      = aws_subnet.kafka_subnet_c.id
  route_table_id = data.aws_route_table.private.id
}

# =============================================================================
# SECURITY GROUP — Kafka
#
# Not created in the VPC module (no kafka_sg_id output exists there).
# Created here to keep the Kafka module self-contained.
#
# Port reference:
#   9092 — Plaintext (BLOCKED — TLS-only policy)
#   9094 — TLS client connections
#   9096 — SASL/SCRAM over TLS client connections (what app servers use)
#   2181 — ZooKeeper (internal coordination — from app servers only)
# =============================================================================
resource "aws_security_group" "kafka_sg" {
  name        = "${var.project_name}-kafka-sg"
  description = "PCS MSK Kafka: SASL/TLS from app servers only"
  vpc_id      = var.vpc_id

  # SASL/SCRAM over TLS — the connection method used by FastAPI Kafka producers/consumers
  ingress {
    description     = "SASL/SCRAM TLS from FastAPI app servers"
    from_port       = 9096
    to_port         = 9096
    protocol        = "tcp"
    security_groups = [var.app_sg_id]
  }

  # TLS client connections (alternative — mTLS or plain TLS without SASL)
  ingress {
    description     = "TLS client connections from app servers"
    from_port       = 9094
    to_port         = 9094
    protocol        = "tcp"
    security_groups = [var.app_sg_id]
  }

  # ZooKeeper — needed by Kafka admin tools and topic management
  ingress {
    description     = "ZooKeeper from app servers — topic administration only"
    from_port       = 2181
    to_port         = 2181
    protocol        = "tcp"
    security_groups = [var.app_sg_id]
  }

  # Broker-to-broker replication (within the security group itself)
  ingress {
    description = "Broker-to-broker replication (inter-broker communication)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    self        = true
  }

  egress {
    description = "All outbound — brokers push metrics to CloudWatch, replicate between nodes"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-kafka-sg"
  }
}

# =============================================================================
# KMS KEY — SASL/SCRAM Secret Encryption
#
# AWS requires that Secrets Manager secrets used for MSK SASL/SCRAM
# authentication are encrypted with a CUSTOMER-MANAGED KMS key.
# The default Secrets Manager service key is NOT accepted by MSK.
# This is the only KMS key in the stack — at-rest broker storage uses
# the AWS-managed MSK key (no extra cost, no key management overhead).
# =============================================================================
resource "aws_kms_key" "msk_scram_key" {
  description             = "PCS MSK SASL/SCRAM secret encryption — required by AWS MSK"
  deletion_window_in_days = 7
  enable_key_rotation     = true

  tags = {
    Name = "${var.project_name}-msk-scram-kms-key"
  }
}

resource "aws_kms_alias" "msk_scram_key_alias" {
  name          = "alias/${var.project_name}-msk-scram"
  target_key_id = aws_kms_key.msk_scram_key.key_id
}

# =============================================================================
# SASL/SCRAM CREDENTIALS — Stored in Secrets Manager
#
# MSK SASL/SCRAM secret naming rule: name MUST start with "AmazonMSK_"
# FastAPI Kafka producers retrieve these credentials at startup via
# get_secret_value, then pass them to the confluent-kafka or aiokafka client.
# =============================================================================
resource "random_password" "kafka_user_password" {
  length  = 32
  special = false  # Kafka SASL passwords work best without special characters
}

resource "aws_secretsmanager_secret" "kafka_scram_secret" {
  name        = "AmazonMSK_${var.project_name}_kafka_user"
  description = "PCS MSK SASL/SCRAM credentials for Kafka producers and consumers"
  kms_key_id  = aws_kms_key.msk_scram_key.arn  # Customer-managed key — MSK requirement

  recovery_window_in_days = 7

  tags = {
    Name = "${var.project_name}-kafka-scram-secret"
  }
}

resource "aws_secretsmanager_secret_version" "kafka_scram_secret_version" {
  secret_id = aws_secretsmanager_secret.kafka_scram_secret.id
  secret_string = jsonencode({
    username = var.kafka_username
    password = random_password.kafka_user_password.result
  })
}

# =============================================================================
# MSK CONFIGURATION — Custom Broker Properties
#
# These server.properties override the MSK defaults for PCS workload:
# high write throughput (cargo manifests), multi-consumer fanout
# (customs, terminal, port authority all consuming same topics).
# =============================================================================
resource "aws_msk_configuration" "pcs_kafka_config" {
  name           = "${var.project_name}-kafka-3-6-config"
  description    = "PCS MSK Kafka 3.6 — port operations broker configuration"
  kafka_versions = ["3.6.0"]

  server_properties = <<-PROPERTIES
    # ── Topic defaults ──────────────────────────────────────────────────────
    # Topics created by the create_kafka_topics.sh script override these,
    # but they apply to any topic created without explicit settings.
    auto.create.topics.enable=false
    default.replication.factor=3
    num.partitions=4
    log.retention.hours=168

    # ── Durability: require 2 of 3 replicas to acknowledge writes ───────────
    # With min.insync.replicas=2, the cluster tolerates one broker failure
    # while still accepting producer writes (acks=all). This is the minimum
    # acceptable setting for cargo manifest and customs declaration topics
    # where data loss would trigger a customs compliance incident.
    min.insync.replicas=2

    # ── Internal topic replication ───────────────────────────────────────────
    offsets.topic.replication.factor=3
    transaction.state.log.replication.factor=3
    transaction.state.log.min.isr=2

    # ── Log segment and compaction ───────────────────────────────────────────
    log.segment.bytes=536870912
    log.cleanup.policy=delete

    # ── Connection tuning ────────────────────────────────────────────────────
    # Max request size: 10 MB — accommodates large cargo manifest JSON payloads
    message.max.bytes=10485760
    replica.fetch.max.bytes=10485760

    # Allow producers to compress messages (snappy is CPU-efficient)
    compression.type=producer

    # ── Metrics ──────────────────────────────────────────────────────────────
    # JMX metrics enabled — picked up by Prometheus JMX exporter in Week 9
    kafka.metrics.reporters=
  PROPERTIES
}

# =============================================================================
# MSK CLUSTER — Kafka 3.6.0
# =============================================================================
resource "aws_msk_cluster" "pcs_kafka" {
  cluster_name           = "${var.project_name}-kafka"
  kafka_version          = "3.6.0"
  number_of_broker_nodes = 3

  broker_node_group_info {
    instance_type = var.kafka_broker_instance_type

    # Three unique subnet IDs required — see comment at aws_subnet.kafka_subnet_c
    client_subnets = [
      var.private_subnet_ids[0],    # Broker 1 — me-south-1a (private subnet)
      var.private_subnet_ids[1],    # Broker 2 — me-south-1b (private subnet)
      aws_subnet.kafka_subnet_c.id, # Broker 3 — me-south-1a (dedicated Kafka subnet)
    ]

    security_groups = [aws_security_group.kafka_sg.id]

    storage_info {
      ebs_storage_info {
        volume_size = var.kafka_broker_storage_gb
        # Provisioned throughput off at launch — enable if broker I/O becomes the bottleneck
        provisioned_throughput {
          enabled = false
        }
      }
    }
  }

  # ── Encryption ─────────────────────────────────────────────────────────────
  encryption_info {
    encryption_in_transit {
      client_broker = "TLS"   # Reject plaintext connections — TLS only
      in_cluster    = true    # Encrypt broker-to-broker replication traffic
    }
    # at_rest: AWS-managed MSK KMS key (no key ARN = AWS default managed CMK)
  }

  # ── Authentication ─────────────────────────────────────────────────────────
  client_authentication {
    sasl {
      scram = true   # SASL/SCRAM via Secrets Manager (see aws_msk_scram_secret_association)
    }
    unauthenticated_access {
      enabled = false  # No anonymous connections
    }
  }

  # ── Custom broker configuration ────────────────────────────────────────────
  configuration_info {
    arn      = aws_msk_configuration.pcs_kafka_config.arn
    revision = aws_msk_configuration.pcs_kafka_config.latest_revision
  }

  # ── Monitoring ─────────────────────────────────────────────────────────────
  # PER_BROKER: per-broker metrics for BytesIn, BytesOut, PartitionCount, etc.
  # Essential for identifying hot brokers during cargo manifest bulk uploads.
  enhanced_monitoring = "PER_BROKER"

  open_monitoring {
    prometheus {
      jmx_exporter  { enabled_in_broker = true }   # JVM + Kafka JMX metrics
      node_exporter { enabled_in_broker = true }   # OS-level CPU/disk/net metrics
    }
  }

  # ── Broker logs → CloudWatch ───────────────────────────────────────────────
  logging_info {
    broker_logs {
      cloudwatch_logs {
        enabled   = true
        log_group = aws_cloudwatch_log_group.msk_broker_logs.name
      }
    }
  }

  tags = {
    Name        = "${var.project_name}-kafka"
    Description = "PCS event streaming backbone — vessel, cargo, customs, container, gate"
  }
}

# Link the SCRAM secret to the MSK cluster
resource "aws_msk_scram_secret_association" "pcs_kafka_scram" {
  cluster_arn     = aws_msk_cluster.pcs_kafka.arn
  secret_arn_list = [aws_secretsmanager_secret.kafka_scram_secret.arn]

  depends_on = [aws_secretsmanager_secret_version.kafka_scram_secret_version]
}

# =============================================================================
# CLOUDWATCH LOG GROUPS
# Pre-create so retention policy is set before brokers start writing.
# =============================================================================
resource "aws_cloudwatch_log_group" "msk_broker_logs" {
  name              = "/aws/msk/brokers/${var.project_name}-kafka"
  retention_in_days = 14  # 14 days: sufficient for incident investigation

  tags = {
    Name = "${var.project_name}-msk-broker-logs"
  }
}

# =============================================================================
# CLOUDWATCH ALARMS
# Sized for kafka.m5.large (2 vCPU, 8 GB RAM) with 3 brokers.
# =============================================================================

# Under-replicated partitions > 0 = a broker is behind or failed.
# This is the highest-priority Kafka alarm — data loss risk until resolved.
resource "aws_cloudwatch_metric_alarm" "kafka_under_replicated_partitions" {
  alarm_name          = "${var.project_name}-kafka-under-replicated-partitions"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "UnderReplicatedPartitions"
  namespace           = "AWS/Kafka"
  period              = 60
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "PCS Kafka has under-replicated partitions — broker may be down or lagging. Cargo/customs data at risk."
  treat_missing_data  = "notBreaching"

  dimensions = {
    "Cluster Name" = aws_msk_cluster.pcs_kafka.cluster_name
  }
}

# Offline partitions = topic partition has no leader = producers get errors
resource "aws_cloudwatch_metric_alarm" "kafka_offline_partitions" {
  alarm_name          = "${var.project_name}-kafka-offline-partitions"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "OfflinePartitionsCount"
  namespace           = "AWS/Kafka"
  period              = 60
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "PCS Kafka has offline partitions — FastAPI producers will fail. Immediate action required."
  treat_missing_data  = "notBreaching"

  dimensions = {
    "Cluster Name" = aws_msk_cluster.pcs_kafka.cluster_name
  }
}

# Disk usage > 70% — give time to scale storage before hitting the 100 GB limit
resource "aws_cloudwatch_metric_alarm" "kafka_disk_used" {
  alarm_name          = "${var.project_name}-kafka-disk-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "KafkaDataLogsDiskUsed"
  namespace           = "AWS/Kafka"
  period              = 300
  statistic           = "Average"
  threshold           = 70  # percent
  alarm_description   = "PCS Kafka broker disk above 70% — increase storage or reduce retention before brokers reject writes."
  treat_missing_data  = "notBreaching"

  dimensions = {
    "Cluster Name" = aws_msk_cluster.pcs_kafka.cluster_name
  }
}

# Consumer lag on cargo.manifests — if consumers fall behind, cargo release is delayed
resource "aws_cloudwatch_metric_alarm" "kafka_consumer_lag" {
  alarm_name          = "${var.project_name}-kafka-consumer-lag-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "EstimatedMaxTimeLag"
  namespace           = "AWS/Kafka"
  period              = 300
  statistic           = "Maximum"
  threshold           = 60  # seconds
  alarm_description   = "PCS Kafka consumer lag above 60 seconds — cargo or customs processing is falling behind."
  treat_missing_data  = "notBreaching"

  dimensions = {
    "Cluster Name" = aws_msk_cluster.pcs_kafka.cluster_name
  }
}
