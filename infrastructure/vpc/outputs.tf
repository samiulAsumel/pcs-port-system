# =============================================================================
# PCS Port Community System — VPC Module Outputs
# These values are consumed by other modules: RDS, ElastiCache, EKS, ALB.
# =============================================================================

# --- VPC ---------------------------------------------------------------
output "vpc_id" {
  description = "ID of the PCS VPC. Passed to all other infrastructure modules."
  value       = aws_vpc.pcs_vpc.id
}

output "vpc_cidr" {
  description = "CIDR block of the PCS VPC. Used to configure intra-VPC security group rules."
  value       = aws_vpc.pcs_vpc.cidr_block
}

# --- Subnets -----------------------------------------------------------
output "public_subnet_ids" {
  description = "IDs of public subnets (AZ-A, AZ-B). Pass to ALB module for load balancer placement."
  value       = [aws_subnet.public_a.id, aws_subnet.public_b.id]
}

output "private_subnet_ids" {
  description = "IDs of private subnets (AZ-A, AZ-B). Pass to EKS/EC2 module for FastAPI app servers."
  value       = [aws_subnet.private_a.id, aws_subnet.private_b.id]
}

output "database_subnet_ids" {
  description = "IDs of database subnets (AZ-A, AZ-B). Pass to RDS module for Multi-AZ PostgreSQL."
  value       = [aws_subnet.database_a.id, aws_subnet.database_b.id]
}

output "db_subnet_group_name" {
  description = "Name of the RDS DB subnet group. Reference this directly in the RDS module."
  value       = aws_db_subnet_group.pcs_db_subnet_group.name
}

# --- Gateways ----------------------------------------------------------
output "internet_gateway_id" {
  description = "ID of the Internet Gateway attached to the PCS VPC."
  value       = aws_internet_gateway.pcs_igw.id
}

output "nat_gateway_id" {
  description = "ID of the NAT Gateway. Private app servers use this for AIS feed and ZATCA API calls."
  value       = aws_nat_gateway.pcs_nat_gw.id
}

output "nat_gateway_public_ip" {
  description = "Public EIP of the NAT Gateway. Whitelist this IP with the ZATCA customs API and AIS providers."
  value       = aws_eip.nat_eip.public_ip
}

# --- Security Groups ---------------------------------------------------
output "alb_sg_id" {
  description = "Security group ID for the Application Load Balancer. Attach to ALB resource."
  value       = aws_security_group.alb_sg.id
}

output "app_sg_id" {
  description = "Security group ID for FastAPI application servers. Attach to EKS nodes or EC2 instances."
  value       = aws_security_group.app_sg.id
}

output "rds_sg_id" {
  description = "Security group ID for RDS PostgreSQL. Pass to RDS module — allows only app_sg ingress."
  value       = aws_security_group.rds_sg.id
}

output "redis_sg_id" {
  description = "Security group ID for ElastiCache Redis. Pass to ElastiCache module — allows only app_sg ingress."
  value       = aws_security_group.redis_sg.id
}

# --- Availability Zones ------------------------------------------------
output "availability_zones" {
  description = "Availability zones used by PCS subnets."
  value       = ["${var.aws_region}a", "${var.aws_region}b"]
}
