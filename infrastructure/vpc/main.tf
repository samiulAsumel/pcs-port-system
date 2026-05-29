# =============================================================================
# PCS Port Community System — AWS Network Infrastructure
# Region: me-south-1 (Bahrain) — Saudi data residency compliance
# Architecture: Multi-AZ VPC with public/private/database subnet tiers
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

# -----------------------------------------------------------------------------
# Local values — shared tags applied to every resource
# -----------------------------------------------------------------------------
locals {
  common_tags = {
    Project     = "PCS-PortCommunitySystem"
    Environment = var.environment
    ManagedBy   = "Terraform"
    Owner       = "PortAuthority-IT"
  }
}

# =============================================================================
# VPC
# Single VPC for the entire PCS platform. All port stakeholders (shipping lines,
# freight forwarders, customs, port authority) communicate through services
# hosted inside this network boundary.
# =============================================================================
resource "aws_vpc" "pcs_vpc" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true  # Required for RDS endpoint resolution
  enable_dns_support   = true

  tags = {
    Name = "${var.project_name}-vpc"
  }
}

# =============================================================================
# SUBNETS — Three-tier layout across two Availability Zones
# AZ-A = me-south-1a | AZ-B = me-south-1b
# =============================================================================

# --- Public Subnets (Application Load Balancer) ----------------------------
# Receives inbound HTTPS traffic from shipping lines, freight forwarders,
# customs agents, and port authority web portals. ALB only — no app servers here.
resource "aws_subnet" "public_a" {
  vpc_id                  = aws_vpc.pcs_vpc.id
  cidr_block              = var.public_subnet_cidrs[0]
  availability_zone       = "${var.aws_region}a"
  map_public_ip_on_launch = false  # ALB gets its own EIP; instances stay private

  tags = {
    Name = "${var.project_name}-public-subnet-a"
    Tier = "public"
  }
}

resource "aws_subnet" "public_b" {
  vpc_id                  = aws_vpc.pcs_vpc.id
  cidr_block              = var.public_subnet_cidrs[1]
  availability_zone       = "${var.aws_region}b"
  map_public_ip_on_launch = false

  tags = {
    Name = "${var.project_name}-public-subnet-b"
    Tier = "public"
  }
}

# --- Private Subnets (FastAPI Application Servers) -------------------------
# Hosts the PCS FastAPI backend: vessel tracking, cargo manifests, berth
# scheduling, and stakeholder APIs. No direct internet exposure.
# Outbound internet access goes through NAT Gateway (for AIS feed calls, etc.)
resource "aws_subnet" "private_a" {
  vpc_id            = aws_vpc.pcs_vpc.id
  cidr_block        = var.private_subnet_cidrs[0]
  availability_zone = "${var.aws_region}a"

  tags = {
    Name = "${var.project_name}-private-subnet-a"
    Tier = "private"
  }
}

resource "aws_subnet" "private_b" {
  vpc_id            = aws_vpc.pcs_vpc.id
  cidr_block        = var.private_subnet_cidrs[1]
  availability_zone = "${var.aws_region}b"

  tags = {
    Name = "${var.project_name}-private-subnet-b"
    Tier = "private"
  }
}

# --- Database Subnets (RDS PostgreSQL Multi-AZ) ----------------------------
# Isolated tier for the PCS operational database: vessel records, cargo manifests,
# customs declarations, stakeholder accounts, and audit logs.
# No route to internet — data never leaves the VPC boundary.
resource "aws_subnet" "database_a" {
  vpc_id            = aws_vpc.pcs_vpc.id
  cidr_block        = var.database_subnet_cidrs[0]
  availability_zone = "${var.aws_region}a"

  tags = {
    Name = "${var.project_name}-database-subnet-a"
    Tier = "database"
  }
}

resource "aws_subnet" "database_b" {
  vpc_id            = aws_vpc.pcs_vpc.id
  cidr_block        = var.database_subnet_cidrs[1]
  availability_zone = "${var.aws_region}b"

  tags = {
    Name = "${var.project_name}-database-subnet-b"
    Tier = "database"
  }
}

# RDS subnet group — tells RDS which subnets are eligible for Multi-AZ placement
resource "aws_db_subnet_group" "pcs_db_subnet_group" {
  name       = "${var.project_name}-db-subnet-group"
  subnet_ids = [aws_subnet.database_a.id, aws_subnet.database_b.id]

  tags = {
    Name = "${var.project_name}-db-subnet-group"
  }
}

# =============================================================================
# INTERNET GATEWAY
# Single entry/exit for all internet-bound traffic from public subnets.
# ALB uses this to serve HTTPS to port stakeholders worldwide.
# =============================================================================
resource "aws_internet_gateway" "pcs_igw" {
  vpc_id = aws_vpc.pcs_vpc.id

  tags = {
    Name = "${var.project_name}-igw"
  }
}

# =============================================================================
# ELASTIC IP + NAT GATEWAY
# Private app servers need outbound internet to call:
#   - AIS (Automatic Identification System) vessel tracking feeds
#   - ZATCA customs API (Saudi Tax and Customs Authority)
#   - External carrier/shipping line APIs
# NAT Gateway placed in public subnet AZ-A. For full HA, add a second in AZ-B.
# =============================================================================
resource "aws_eip" "nat_eip" {
  domain = "vpc"

  tags = {
    Name = "${var.project_name}-nat-eip"
  }

  depends_on = [aws_internet_gateway.pcs_igw]
}

resource "aws_nat_gateway" "pcs_nat_gw" {
  allocation_id = aws_eip.nat_eip.id
  subnet_id     = aws_subnet.public_a.id  # Placed in AZ-A public subnet

  tags = {
    Name = "${var.project_name}-nat-gw"
  }

  depends_on = [aws_internet_gateway.pcs_igw]
}

# =============================================================================
# ROUTE TABLES
# =============================================================================

# --- Public Route Table ---
# Routes all non-VPC traffic (0.0.0.0/0) to the Internet Gateway.
# Used by public subnets hosting the Application Load Balancer.
resource "aws_route_table" "public_rt" {
  vpc_id = aws_vpc.pcs_vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.pcs_igw.id
  }

  tags = {
    Name = "${var.project_name}-public-rt"
  }
}

resource "aws_route_table_association" "public_a_assoc" {
  subnet_id      = aws_subnet.public_a.id
  route_table_id = aws_route_table.public_rt.id
}

resource "aws_route_table_association" "public_b_assoc" {
  subnet_id      = aws_subnet.public_b.id
  route_table_id = aws_route_table.public_rt.id
}

# --- Private Route Table ---
# Routes outbound internet traffic through NAT Gateway (no inbound from internet).
# FastAPI servers use this to call AIS feeds and ZATCA customs endpoints.
resource "aws_route_table" "private_rt" {
  vpc_id = aws_vpc.pcs_vpc.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.pcs_nat_gw.id
  }

  tags = {
    Name = "${var.project_name}-private-rt"
  }
}

resource "aws_route_table_association" "private_a_assoc" {
  subnet_id      = aws_subnet.private_a.id
  route_table_id = aws_route_table.private_rt.id
}

resource "aws_route_table_association" "private_b_assoc" {
  subnet_id      = aws_subnet.private_b.id
  route_table_id = aws_route_table.private_rt.id
}

# --- Database Route Table ---
# No route to internet — database tier is fully isolated.
# Traffic flows only within the VPC (app servers → RDS).
resource "aws_route_table" "database_rt" {
  vpc_id = aws_vpc.pcs_vpc.id

  tags = {
    Name = "${var.project_name}-database-rt"
  }
}

resource "aws_route_table_association" "database_a_assoc" {
  subnet_id      = aws_subnet.database_a.id
  route_table_id = aws_route_table.database_rt.id
}

resource "aws_route_table_association" "database_b_assoc" {
  subnet_id      = aws_subnet.database_b.id
  route_table_id = aws_route_table.database_rt.id
}

# =============================================================================
# SECURITY GROUPS
# Principle of least privilege — each tier only accepts traffic from the
# tier directly above it in the stack. No lateral movement possible.
# =============================================================================

# --- 1. ALB Security Group ---------------------------------------------------
# Faces the public internet. Accepts HTTP (port 80) for redirect to HTTPS,
# and HTTPS (port 443) for all PCS stakeholder portal traffic.
resource "aws_security_group" "alb_sg" {
  name        = "${var.project_name}-alb-sg"
  description = "PCS ALB: accepts HTTP/HTTPS from internet for stakeholder portals"
  vpc_id      = aws_vpc.pcs_vpc.id

  ingress {
    description = "HTTP from internet — redirected to HTTPS by ALB listener rule"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTPS from internet — shipping lines, freight forwarders, customs"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "All outbound — ALB forwards to FastAPI app servers on port 8000"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-alb-sg"
  }
}

# --- 2. Application Security Group -------------------------------------------
# FastAPI backend servers. Only accepts traffic from the ALB — not from the
# internet. Port 8000 is the FastAPI/Uvicorn default port.
resource "aws_security_group" "app_sg" {
  name        = "${var.project_name}-app-sg"
  description = "PCS FastAPI servers: accepts port 8000 only from ALB"
  vpc_id      = aws_vpc.pcs_vpc.id

  ingress {
    description     = "FastAPI from ALB only — vessel/cargo/customs API endpoints"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb_sg.id]
  }

  egress {
    description = "All outbound — needed for RDS, Redis, Kafka, AIS feed, ZATCA API"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-app-sg"
  }
}

# --- 3. RDS Security Group ---------------------------------------------------
# PostgreSQL database. Strictly accepts connections only from app servers.
# Stores all PCS operational data: vessels, cargo, customs declarations, users.
resource "aws_security_group" "rds_sg" {
  name        = "${var.project_name}-rds-sg"
  description = "PCS RDS PostgreSQL: accepts port 5432 only from app servers"
  vpc_id      = aws_vpc.pcs_vpc.id

  ingress {
    description     = "PostgreSQL from FastAPI app servers only — no public access"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app_sg.id]
  }

  # No egress rule — RDS is a managed service; AWS handles response traffic
  # via connection tracking. Explicit deny-all egress enforces zero outbound.

  tags = {
    Name = "${var.project_name}-rds-sg"
  }
}

# --- 4. Redis Security Group -------------------------------------------------
# ElastiCache Redis. Used for: session tokens, rate limiting per stakeholder,
# vessel position caching from AIS feed, and FastAPI response caching.
resource "aws_security_group" "redis_sg" {
  name        = "${var.project_name}-redis-sg"
  description = "PCS Redis: accepts port 6379 only from app servers"
  vpc_id      = aws_vpc.pcs_vpc.id

  ingress {
    description     = "Redis from FastAPI app servers only — session and AIS cache"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.app_sg.id]
  }

  tags = {
    Name = "${var.project_name}-redis-sg"
  }
}

# =============================================================================
# VPC FLOW LOGS
# Captures all network traffic metadata for security auditing and compliance.
# Required for Saudi CITC/NCA cybersecurity regulations and port audit trails.
# =============================================================================
resource "aws_cloudwatch_log_group" "vpc_flow_logs" {
  name              = "/aws/vpc/pcs-flow-logs"
  retention_in_days = 90  # 90-day retention for compliance audit window

  tags = {
    Name = "${var.project_name}-vpc-flow-logs"
  }
}

resource "aws_iam_role" "vpc_flow_log_role" {
  name = "${var.project_name}-vpc-flow-log-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "vpc_flow_log_policy" {
  name = "${var.project_name}-vpc-flow-log-policy"
  role = aws_iam_role.vpc_flow_log_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogGroups",
        "logs:DescribeLogStreams"
      ]
      Resource = "*"
    }]
  })
}

resource "aws_flow_log" "pcs_vpc_flow_log" {
  vpc_id          = aws_vpc.pcs_vpc.id
  traffic_type    = "ALL"  # Capture ACCEPT + REJECT for full audit trail
  iam_role_arn    = aws_iam_role.vpc_flow_log_role.arn
  log_destination = aws_cloudwatch_log_group.vpc_flow_logs.arn

  tags = {
    Name = "${var.project_name}-vpc-flow-log"
  }
}
