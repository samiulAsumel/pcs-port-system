# =============================================================================
# PCS Port Community System — RDS PostgreSQL 16 Infrastructure
# Region: me-south-1 (Bahrain) | Multi-AZ for 24/7 port operations
# Databases: pcs_core (transactional) + pcs_audit (immutable audit log)
# =============================================================================

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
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
# IAM ROLE — Enhanced Monitoring
# Grants RDS permission to publish OS-level metrics (CPU, memory, disk I/O,
# swap) to CloudWatch every 60 seconds. Essential for diagnosing slow manifest
# processing and connection saturation during vessel arrival peaks.
# =============================================================================
resource "aws_iam_role" "rds_monitoring_role" {
  name = "${var.project_name}-rds-monitoring-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "monitoring.rds.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "rds_monitoring_policy" {
  role       = aws_iam_role.rds_monitoring_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
}

# =============================================================================
# PARAMETER GROUP — PostgreSQL 16 Tuning
# Custom settings for the PCS workload: high concurrency from multiple
# stakeholder portals, mixed OLTP (vessel operations) + reporting (audit).
# =============================================================================
resource "aws_db_parameter_group" "pcs_pg16" {
  name        = "${var.project_name}-postgres16-params"
  family      = "postgres16"
  description = "PCS PostgreSQL 16 — tuned for port operations workload"

  # Maximum simultaneous connections across all PCS services:
  # shipping line portal, freight forwarder API, customs bridge, port authority UI
  parameter {
    name         = "max_connections"
    value        = "500"
    apply_method = "pending-reboot"
  }

  # Shared buffer pool = 25% of instance RAM (dynamic — works if instance is scaled up)
  # db.t3.large = 8 GB RAM → shared_buffers = 2 GB
  # Formula: DBInstanceClassMemory (bytes) / 32768 = 25% of RAM in 8kB pages
  parameter {
    name         = "shared_buffers"
    value        = "{DBInstanceClassMemory/32768}"
    apply_method = "pending-reboot"
  }

  # Log any query taking over 1 second — captures slow manifest queries and
  # ZATCA customs declaration lookups for Performance Insights analysis
  parameter {
    name         = "log_min_duration_statement"
    value        = "1000"
    apply_method = "immediate"
  }

  # Log connection events — required for Saudi NCA cybersecurity audit trail
  parameter {
    name         = "log_connections"
    value        = "1"
    apply_method = "immediate"
  }

  parameter {
    name         = "log_disconnections"
    value        = "1"
    apply_method = "immediate"
  }

  # Log checkpoint activity — helps tune checkpoint frequency under heavy write load
  # (cargo manifest bulk uploads, container status updates)
  parameter {
    name         = "log_checkpoints"
    value        = "1"
    apply_method = "immediate"
  }

  # Log any lock waits — critical for detecting contention on vessel_calls table
  # when multiple agents update the same vessel simultaneously
  parameter {
    name         = "log_lock_waits"
    value        = "1"
    apply_method = "immediate"
  }

  # Work memory per sort/hash operation (for complex cargo manifest queries)
  # 64 MB per operation × 500 connections = bounded memory usage
  parameter {
    name         = "work_mem"
    value        = "65536"  # 64 MB in kB
    apply_method = "immediate"
  }

  # Checkpointing: spread writes over 90% of the checkpoint interval to reduce I/O spikes
  parameter {
    name         = "checkpoint_completion_target"
    value        = "0.9"
    apply_method = "immediate"
  }

  tags = {
    Name = "${var.project_name}-postgres16-params"
  }
}

# =============================================================================
# RDS INSTANCE — PostgreSQL 16.2 Multi-AZ
#
# pcs_core   — Created at provisioning time via db_name parameter.
#              Stores: vessel_calls, cargo_manifests, container_events,
#              stakeholder_accounts, berth_schedules, customs_declarations
#
# pcs_audit  — Created post-provisioning via init.sql.
#              Immutable append-only audit log. Separate DB enforces that
#              application code cannot UPDATE or DELETE audit records.
# =============================================================================
resource "aws_db_instance" "pcs_postgres" {
  identifier = "${var.project_name}-postgres"

  # Engine
  engine               = "postgres"
  engine_version       = "16.2"
  instance_class       = var.db_instance_class

  # pcs_core created here; pcs_audit created by init.sql (see infrastructure/rds/init.sql)
  db_name  = "pcs_core"
  username = var.db_master_username

  # RDS-managed Secrets Manager rotation — no hardcoded password anywhere.
  # AWS creates the secret, rotates it automatically, and keeps the ARN stable.
  # App servers retrieve credentials at startup via: aws secretsmanager get-secret-value
  manage_master_user_password = true

  # Storage — gp3 gives better baseline IOPS than gp2 at same cost.
  # Autoscaling kicks in when usage exceeds 10% of allocated storage.
  allocated_storage     = var.db_allocated_storage
  max_allocated_storage = var.db_max_allocated_storage
  storage_type          = "gp3"
  storage_encrypted     = true  # AES-256 encryption at rest — required for PDPL compliance

  # High availability — Multi-AZ deploys a synchronous standby in me-south-1b.
  # Automatic failover in ~60 seconds. Port cannot afford downtime during vessel arrivals.
  multi_az = true

  # Network — placed in isolated database subnets, protected by rds-sg
  db_subnet_group_name   = var.db_subnet_group_name
  vpc_security_group_ids = [var.rds_sg_id]
  publicly_accessible    = false  # Never reachable from internet

  # Custom parameter group defined above
  parameter_group_name = aws_db_parameter_group.pcs_pg16.name

  # Backups — 7-day retention with point-in-time recovery (PITR).
  # Backup window ends before maintenance window begins (no overlap).
  backup_retention_period   = 7
  backup_window             = "00:00-02:00"      # 03:00–05:00 AST — quietest port period
  maintenance_window        = "fri:02:00-fri:04:00"  # 05:00–07:00 AST Friday — off-peak

  # Snapshot taken before destroy (protection against accidental terraform destroy)
  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.project_name}-postgres-final-snapshot-${formatdate("YYYYMMDD", timestamp())}"

  # Performance Insights — 7-day free tier.
  # Use to identify top SQL statements slowing down manifest queries.
  performance_insights_enabled          = true
  performance_insights_retention_period = 7

  # Enhanced monitoring — OS metrics every 60 seconds in CloudWatch
  monitoring_interval = 60
  monitoring_role_arn = aws_iam_role.rds_monitoring_role.arn

  # Export PostgreSQL logs and version upgrade logs to CloudWatch
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]

  # Prevent accidental minor version upgrades from changing behaviour
  auto_minor_version_upgrade = false

  tags = {
    Name        = "${var.project_name}-postgres"
    Description = "PCS primary PostgreSQL — vessel ops, cargo, customs, stakeholders"
  }

  lifecycle {
    # Prevent Terraform from destroying the instance if instance class or
    # storage changes are made — require explicit plan review first
    prevent_destroy = true
  }
}

# =============================================================================
# CLOUDWATCH LOG GROUPS
# Pre-create log groups so retention policy is set before RDS starts writing.
# Without this, logs land in a group with infinite retention (cost risk).
# =============================================================================
resource "aws_cloudwatch_log_group" "rds_postgresql" {
  name              = "/aws/rds/instance/${var.project_name}-postgres/postgresql"
  retention_in_days = 30  # 30 days: enough for incident investigation + Saudi audit requirements

  tags = {
    Name = "${var.project_name}-rds-postgresql-logs"
  }
}

resource "aws_cloudwatch_log_group" "rds_upgrade" {
  name              = "/aws/rds/instance/${var.project_name}-postgres/upgrade"
  retention_in_days = 90  # Upgrade logs kept longer for compliance evidence

  tags = {
    Name = "${var.project_name}-rds-upgrade-logs"
  }
}

# =============================================================================
# CLOUDWATCH ALARMS
# Alert thresholds sized for db.t3.large under port operations load.
# Wire these to an SNS topic connected to PagerDuty or email in Week 9.
# =============================================================================

# CPU — 80% threshold gives ~10 minutes warning before performance degrades
resource "aws_cloudwatch_metric_alarm" "rds_cpu_high" {
  alarm_name          = "${var.project_name}-rds-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2   # Two consecutive 5-min periods before alerting
  metric_name         = "CPUUtilization"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "PCS RDS CPU above 80% — check active connections and slow query log"
  treat_missing_data  = "notBreaching"

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.pcs_postgres.id
  }
}

# Storage — alert at 20 GB free so there is time to act before autoscaling hits the 500 GB cap
resource "aws_cloudwatch_metric_alarm" "rds_storage_low" {
  alarm_name          = "${var.project_name}-rds-storage-low"
  comparison_operator = "LessThanThreshold"
  evaluation_periods  = 1
  metric_name         = "FreeStorageSpace"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 20000000000  # 20 GB in bytes
  alarm_description   = "PCS RDS free storage below 20 GB — autoscaling active or approaching 500 GB cap"
  treat_missing_data  = "notBreaching"

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.pcs_postgres.id
  }
}

# Connections — alert at 400 (80% of max_connections=500) to prevent connection exhaustion
# Symptom: FastAPI startup fails with "remaining connection slots reserved for replication"
resource "aws_cloudwatch_metric_alarm" "rds_connections_high" {
  alarm_name          = "${var.project_name}-rds-connections-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "DatabaseConnections"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 400
  alarm_description   = "PCS RDS connections above 400 — approaching max_connections limit of 500"
  treat_missing_data  = "notBreaching"

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.pcs_postgres.id
  }
}

# Replication lag — Multi-AZ standby lag above 30 seconds means failover will lose data
resource "aws_cloudwatch_metric_alarm" "rds_replica_lag" {
  alarm_name          = "${var.project_name}-rds-replica-lag"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "ReplicaLag"
  namespace           = "AWS/RDS"
  period              = 60
  statistic           = "Average"
  threshold           = 30  # seconds
  alarm_description   = "PCS RDS Multi-AZ standby lag above 30 seconds — failover risk"
  treat_missing_data  = "notBreaching"

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.pcs_postgres.id
  }
}
