# =============================================================================
# PCS Port Community System — ElastiCache Redis 7.2 Infrastructure
# Region: me-south-1 (Bahrain)
# Topology: 1 primary + 1 replica across 2 AZs (Redis Sentinel / replication group)
# Purpose: Vessel lookup cache, container status cache, berth schedule, user sessions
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
# AUTH TOKEN — Redis AUTH via AWS Secrets Manager
# ElastiCache requires an auth token when transit_encryption_enabled = true.
# The token is generated here, stored in Secrets Manager, and retrieved by
# FastAPI at startup. App servers never see the plaintext token in code.
#
# Redis AUTH token constraints:
#   - 16–128 characters
#   - Alphanumeric only (special characters cause connection failures in some
#     Redis clients — keeping it alphanum is the safe production choice)
# =============================================================================
resource "random_password" "redis_auth_token" {
  length  = 64
  special = false  # Alphanumeric only — avoids client escaping bugs
  upper   = true
  lower   = true
  numeric = true
}

resource "aws_secretsmanager_secret" "redis_auth_token" {
  name                    = "${var.project_name}/redis/auth-token"
  description             = "PCS ElastiCache Redis AUTH token. Retrieved by FastAPI at startup."
  recovery_window_in_days = 7  # 7-day recovery window before permanent deletion

  tags = {
    Name = "${var.project_name}-redis-auth-token"
  }
}

resource "aws_secretsmanager_secret_version" "redis_auth_token" {
  secret_id = aws_secretsmanager_secret.redis_auth_token.id
  secret_string = jsonencode({
    auth_token = random_password.redis_auth_token.result
    endpoint   = "${var.project_name}-redis.cache.${var.aws_region}.amazonaws.com"
    port       = 6379
  })
}

# =============================================================================
# PARAMETER GROUP — Redis 7.x Tuning
# Optimised for the PCS mixed workload:
#   - Short-TTL hot data (vessel lookups, container status)
#   - Longer-TTL session tokens (1 hour)
#   - High read throughput from multiple stakeholder portal instances
# =============================================================================
resource "aws_elasticache_parameter_group" "pcs_redis7" {
  name        = "${var.project_name}-redis7-params"
  family      = "redis7"
  description = "PCS Redis 7 — port operations cache tuning"

  # Evict least-recently-used keys when memory is full.
  # Prevents Redis from rejecting writes during vessel arrival traffic spikes.
  # allkeys-lru: evicts any key (not just those with TTL set).
  parameter {
    name  = "maxmemory-policy"
    value = "allkeys-lru"
  }

  # Log slow operations taking longer than 10ms.
  # Helps identify cache stampedes during simultaneous vessel arrivals.
  parameter {
    name  = "slowlog-log-slower-than"
    value = "10000"  # microseconds
  }

  # Keep last 128 slow log entries in memory for inspection
  parameter {
    name  = "slowlog-max-len"
    value = "128"
  }

  # Enable active defragmentation to recover fragmented memory automatically.
  # Important for long-running caches with varied key sizes (vessel vs session data).
  parameter {
    name  = "activedefrag"
    value = "yes"
  }

  tags = {
    Name = "${var.project_name}-redis7-params"
  }
}

# =============================================================================
# SUBNET GROUP
# Redis placed in private subnets (same network tier as FastAPI app servers).
# Protected from external access by redis-sg (port 6379 from app-sg only).
# Using private subnets rather than database subnets keeps the cache layer
# co-located with the app layer — lower latency on every cache hit.
# =============================================================================
resource "aws_elasticache_subnet_group" "pcs_redis_subnet_group" {
  name        = "${var.project_name}-redis-subnet-group"
  description = "PCS Redis subnet group — private subnets across 2 AZs"
  subnet_ids  = var.private_subnet_ids

  tags = {
    Name = "${var.project_name}-redis-subnet-group"
  }
}

# =============================================================================
# REPLICATION GROUP — Redis 7.2 (1 Primary + 1 Replica)
#
# This is Redis Sentinel mode (replication group, cluster_mode disabled).
# Single primary handles all writes. One replica in AZ-B provides:
#   1. Read scaling (FastAPI can direct read-heavy vessel lookups to replica)
#   2. Automatic failover — replica promoted in ~30 seconds if primary fails
#
# NOT cluster mode: PCS data volumes do not require sharding at this scale.
# Cluster mode adds complexity (multi-slot key routing) with no benefit until
# the cache exceeds ~6 GB working set, which requires several years of growth.
# =============================================================================
resource "aws_elasticache_replication_group" "pcs_redis" {
  replication_group_id = "${var.project_name}-redis"
  description          = "PCS Redis 7.2 — vessel cache, container status, berth schedule, user sessions"

  # Engine
  engine               = "redis"
  engine_version       = "7.2"
  node_type            = var.redis_node_type
  port                 = 6379

  # Topology: 1 primary + 1 replica (num_cache_clusters = 2)
  # automatic_failover_enabled requires >= 2 nodes and multi_az_enabled
  num_cache_clusters         = 2
  automatic_failover_enabled = true
  multi_az_enabled           = true

  # Network
  subnet_group_name  = aws_elasticache_subnet_group.pcs_redis_subnet_group.name
  security_group_ids = [var.redis_sg_id]

  # Security — encrypt everything
  at_rest_encryption_enabled = true   # AES-256 encryption of data on SSD
  transit_encryption_enabled = true   # TLS for all client-to-Redis traffic
  transit_encryption_mode    = "required"  # Reject plaintext connections entirely
  auth_token                 = random_password.redis_auth_token.result

  # Custom parameter group defined above
  parameter_group_name = aws_elasticache_parameter_group.pcs_redis7.name

  # Snapshots — 3-day retention for recovery from bad deployments.
  # Snapshot window runs before maintenance window (no overlap).
  snapshot_retention_limit = 3
  snapshot_window          = "22:00-00:00"  # 01:00–03:00 AST Saturday

  # Maintenance window — Saturday 01:00–03:00 UTC (04:00–06:00 AST)
  # Low port activity: Saudi ports have reduced Saturday night operations
  maintenance_window = "sat:01:00-sat:03:00"

  # Keep minor Redis versions stable — upgrade explicitly after testing
  auto_minor_version_upgrade = false

  # Propagate tag changes to cache nodes automatically
  apply_immediately = false  # Apply changes at next maintenance window, not immediately

  tags = {
    Name        = "${var.project_name}-redis"
    Description = "PCS vessel cache, container status, berth schedule, session store"
  }

  # Prevent accidental destruction of the cache cluster
  lifecycle {
    prevent_destroy = true
  }
}

# =============================================================================
# CLOUDWATCH ALARMS
# Sized for cache.t3.medium: 3.09 GB memory, 2 vCPU
# =============================================================================

# Memory — alert when 75% of 3.09 GB is used (≈ 2.37 GB)
# Above this, LRU evictions start and cache hit rate drops
resource "aws_cloudwatch_metric_alarm" "redis_memory_high" {
  alarm_name          = "${var.project_name}-redis-memory-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "DatabaseMemoryUsagePercentage"
  namespace           = "AWS/ElastiCache"
  period              = 300
  statistic           = "Average"
  threshold           = 75
  alarm_description   = "PCS Redis memory above 75% — LRU evictions increasing, cache hit rate degrading"
  treat_missing_data  = "notBreaching"

  dimensions = {
    ReplicationGroupId = aws_elasticache_replication_group.pcs_redis.id
  }
}

# CPU — Redis is single-threaded for commands; 65% is the effective saturation point
resource "aws_cloudwatch_metric_alarm" "redis_cpu_high" {
  alarm_name          = "${var.project_name}-redis-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "EngineCPUUtilization"
  namespace           = "AWS/ElastiCache"
  period              = 300
  statistic           = "Average"
  threshold           = 65
  alarm_description   = "PCS Redis CPU above 65% — single-threaded engine approaching saturation"
  treat_missing_data  = "notBreaching"

  dimensions = {
    ReplicationGroupId = aws_elasticache_replication_group.pcs_redis.id
  }
}

# Evictions — any eviction in production is a signal the cache is undersized
# or TTLs are too long for the working set
resource "aws_cloudwatch_metric_alarm" "redis_evictions" {
  alarm_name          = "${var.project_name}-redis-evictions"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Evictions"
  namespace           = "AWS/ElastiCache"
  period              = 300
  statistic           = "Sum"
  threshold           = 100
  alarm_description   = "PCS Redis evicting keys — cache memory pressure, consider upgrading to cache.r6g.large"
  treat_missing_data  = "notBreaching"

  dimensions = {
    ReplicationGroupId = aws_elasticache_replication_group.pcs_redis.id
  }
}

# Replication lag — if replica is > 10 seconds behind, reads from replica
# will return stale vessel positions or container statuses
resource "aws_cloudwatch_metric_alarm" "redis_replication_lag" {
  alarm_name          = "${var.project_name}-redis-replication-lag"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "ReplicationLag"
  namespace           = "AWS/ElastiCache"
  period              = 60
  statistic           = "Average"
  threshold           = 10  # seconds
  alarm_description   = "PCS Redis replica lag above 10 seconds — stale reads possible for vessel/container data"
  treat_missing_data  = "notBreaching"

  dimensions = {
    ReplicationGroupId = aws_elasticache_replication_group.pcs_redis.id
  }
}
