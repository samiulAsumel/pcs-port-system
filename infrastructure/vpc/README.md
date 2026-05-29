# PCS VPC Module — AWS Network Infrastructure

**Region:** me-south-1 (Bahrain) | **Environment:** Production | **Managed by:** Terraform

This module builds the entire network foundation for the Port Community System on AWS.
Everything else — the application servers, database, cache, and load balancer — sits
on top of what this module provisions.

---

## What This Module Provisions

### Network Layout

```
AWS Region: me-south-1 (Bahrain)
│
└── VPC  10.0.0.0/16
    │
    ├── Public Subnet AZ-A    10.0.1.0/24   ← Application Load Balancer
    ├── Public Subnet AZ-B    10.0.2.0/24   ← Application Load Balancer (failover)
    │
    ├── Private Subnet AZ-A   10.0.10.0/24  ← FastAPI app servers
    ├── Private Subnet AZ-B   10.0.20.0/24  ← FastAPI app servers (failover)
    │
    ├── Database Subnet AZ-A  10.0.30.0/24  ← RDS PostgreSQL (primary)
    └── Database Subnet AZ-B  10.0.40.0/24  ← RDS PostgreSQL (standby)
```

### What Each Layer Does

**Public subnets** — Face the internet. Only the load balancer lives here. Port stakeholders
(shipping lines, freight forwarders, customs officers) connect through the load balancer
on ports 80 and 443. Nothing else is exposed publicly.

**Private subnets** — No direct internet access in. The FastAPI backend runs here.
App servers can still make *outbound* calls (to the AIS vessel tracking feed, to the
ZATCA customs API) through the NAT Gateway.

**Database subnets** — Fully isolated. No internet route in *or* out. Only the app servers
can talk to the database, and only on port 5432 (PostgreSQL).

### Resources Created

| Resource | Count | Purpose |
|---|---|---|
| VPC | 1 | Isolated network for the entire PCS platform |
| Subnets | 6 | Two per tier, across two Availability Zones |
| Internet Gateway | 1 | Entry point for public internet traffic |
| NAT Gateway + EIP | 1 each | Outbound internet for app servers (AIS, ZATCA) |
| Route Tables | 3 | Public → IGW, Private → NAT, Database → isolated |
| Security Groups | 4 | ALB, App, RDS, Redis (strict least-privilege rules) |
| DB Subnet Group | 1 | Tells RDS which subnets it may use |
| VPC Flow Logs | 1 | 90-day traffic audit log (NCA compliance) |

### Security Group Rules

```
Stakeholders (internet)
        │  HTTPS 443 / HTTP 80
        ▼
   [ ALB Security Group ]
        │  Port 8000 only
        ▼
   [ App Security Group ]  ──── Port 5432 only ────▶  [ RDS Security Group ]
                           ──── Port 6379 only ────▶  [ Redis Security Group ]
```

Each layer can only talk to the layer directly below it.
A compromised load balancer cannot reach the database directly.
The database has no path to the internet at all.

---

## Prerequisites

Before running Terraform you need:

1. **AWS CLI installed and configured**
   ```bash
   aws configure
   # Enter your AWS Access Key ID, Secret Access Key, region (me-south-1), output (json)
   ```

2. **Terraform installed (version 1.5.0 or newer)**
   ```bash
   terraform -version
   ```

3. **Sufficient AWS permissions** — your IAM user or role needs:
   - `ec2:*` (for VPC, subnets, gateways, security groups, route tables)
   - `logs:*` (for VPC flow log group)
   - `iam:CreateRole`, `iam:PutRolePolicy` (for the flow log IAM role)

4. **Navigate to this directory**
   ```bash
   cd infrastructure/vpc
   ```

---

## How to Deploy

### Step 1 — Initialise (download AWS provider, set up local state)

```bash
terraform init
```

You will see Terraform download the AWS provider plugin. This only needs to be run once,
or again if you upgrade the provider version.

Expected output:
```
Terraform has been successfully initialized!
```

---

### Step 2 — Preview what will be created (no changes made yet)

```bash
terraform plan -var-file="terraform.tfvars"
```

Read the output carefully. It lists every resource that will be created.
Look for the line at the bottom:

```
Plan: 24 to add, 0 to change, 0 to destroy.
```

If you see anything unexpected in the "destroy" column, stop and investigate before applying.

---

### Step 3 — Apply (this creates real AWS resources and incurs cost)

```bash
terraform apply -var-file="terraform.tfvars"
```

Terraform will print the plan again and ask:

```
Do you want to perform these actions? Enter a value:
```

Type `yes` and press Enter.

Deployment takes approximately **3–5 minutes**. The NAT Gateway takes the longest to provision.

When complete you will see all output values printed, for example:
```
Outputs:
  nat_gateway_public_ip = "x.x.x.x"
  vpc_id                = "vpc-xxxxxxxxxxxxxxxxx"
  ...
```

**Save the `nat_gateway_public_ip` value.** You will need to whitelist it with:
- Your AIS vessel tracking feed provider
- The ZATCA customs API (Saudi Tax and Customs Authority)

---

### Verifying the deployment

Check the AWS Console → VPC → Your VPCs and confirm `pcs-vpc` appears in `me-south-1`.

Or from the terminal:
```bash
terraform output
```

---

## How to Destroy Safely

> **Warning:** Destroying the VPC will terminate all resources inside it.
> Only do this if you are tearing down a test environment.
> Never run destroy against production without written approval.

### Before destroying, check for dependent resources

Other modules (RDS, ElastiCache, EKS) create resources inside this VPC.
If those resources still exist, the VPC destroy will fail — AWS will not delete a VPC
that still contains active resources.

Destroy in this order:
1. Application (EKS / EC2 instances)
2. Database (RDS)
3. Cache (ElastiCache)
4. Load Balancer
5. This VPC module (last)

### Destroy command

```bash
terraform destroy -var-file="terraform.tfvars"
```

Terraform prints the full list of resources to be deleted and asks for confirmation.
Type `yes` only when you are certain.

---

## Output Values and How They Are Used

After a successful `terraform apply`, these values are available via `terraform output`
and are consumed by other infrastructure modules.

| Output | Example Value | Used By |
|---|---|---|
| `vpc_id` | `vpc-0a1b2c3d4e5f` | Every other module — RDS, EKS, ALB, ElastiCache all need the VPC ID |
| `vpc_cidr` | `10.0.0.0/16` | Security group rules that allow traffic from anywhere inside the VPC |
| `public_subnet_ids` | `["subnet-aaa", "subnet-bbb"]` | ALB module — load balancer must be placed in public subnets |
| `private_subnet_ids` | `["subnet-ccc", "subnet-ddd"]` | EKS node group or EC2 — app servers run in private subnets |
| `database_subnet_ids` | `["subnet-eee", "subnet-fff"]` | RDS module — database is placed in isolated database subnets |
| `db_subnet_group_name` | `pcs-db-subnet-group` | RDS module — reference this directly instead of subnet IDs |
| `nat_gateway_public_ip` | `x.x.x.x` | Whitelist with ZATCA API and AIS feed provider |
| `alb_sg_id` | `sg-111` | ALB module — attach to the load balancer resource |
| `app_sg_id` | `sg-222` | EKS / EC2 module — attach to FastAPI application servers |
| `rds_sg_id` | `sg-333` | RDS module — attach to the PostgreSQL instance |
| `redis_sg_id` | `sg-444` | ElastiCache module — attach to the Redis cluster |

### Passing outputs to the next module

In a root `main.tf` that calls multiple modules, pass outputs like this:

```hcl
module "vpc" {
  source = "./infrastructure/vpc"
}

module "rds" {
  source            = "./infrastructure/rds"
  vpc_id            = module.vpc.vpc_id
  subnet_ids        = module.vpc.database_subnet_ids
  db_subnet_group   = module.vpc.db_subnet_group_name
  security_group_id = module.vpc.rds_sg_id
}
```

---

## Cost Estimate (me-south-1, production)

| Resource | Monthly Cost (approx.) |
|---|---|
| NAT Gateway (data + hourly) | $35–60 |
| VPC Flow Logs (CloudWatch) | $5–15 |
| Elastic IP (attached, no charge) | $0 |
| Subnets, route tables, IGW | $0 |
| **Total this module** | **~$40–75 / month** |

The NAT Gateway is the main cost driver. Data transfer fees vary with AIS feed volume.

---

## Files in This Module

```
infrastructure/vpc/
├── main.tf            # All AWS resources
├── variables.tf       # Input variable definitions and validation
├── outputs.tf         # Values exported for other modules
├── terraform.tfvars   # Production values (safe to commit — no secrets here)
└── README.md          # This file
```
