#!/usr/bin/env bash
# =============================================================================
# PCS — Terraform State Backend Bootstrap
#
# Run this ONCE before the first `terraform init`.
# Creates the S3 bucket and DynamoDB table used for remote state storage.
# These resources are managed OUTSIDE Terraform (bootstrapping paradox —
# Terraform cannot manage its own state bucket using the same state bucket).
#
# Prerequisites: AWS CLI v2 configured with admin credentials for me-south-1
#
# Usage:
#   ./scripts/bootstrap_state_backend.sh
#   ./scripts/bootstrap_state_backend.sh --account-id 123456789012
# =============================================================================

set -euo pipefail

# ── Configuration ─────────────────────────────────────────────────────────────
AWS_REGION="me-south-1"
PROJECT_NAME="pcs"
DYNAMODB_TABLE="${PROJECT_NAME}-terraform-state-lock"

# ── Colour output ──────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; BLUE='\033[0;34m'; YELLOW='\033[1;33m'; NC='\033[0m'
log_info()    { echo -e "${BLUE}[BOOTSTRAP] INFO${NC}  $*"; }
log_success() { echo -e "${GREEN}[BOOTSTRAP] OK${NC}    $*"; }
log_warn()    { echo -e "${YELLOW}[BOOTSTRAP] WARN${NC}  $*"; }

# ── Resolve account ID ─────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --account-id) ACCOUNT_ID="$2"; shift 2 ;;
    *) echo "Unknown argument: $1"; exit 1 ;;
  esac
done

if [[ -z "${ACCOUNT_ID:-}" ]]; then
  log_info "Resolving AWS account ID..."
  ACCOUNT_ID=$(aws sts get-caller-identity \
    --region "${AWS_REGION}" \
    --query Account \
    --output text)
fi

S3_BUCKET="${PROJECT_NAME}-terraform-state-${ACCOUNT_ID}"
log_info "Account ID : ${ACCOUNT_ID}"
log_info "S3 Bucket  : ${S3_BUCKET}"
log_info "DynamoDB   : ${DYNAMODB_TABLE}"
log_info "Region     : ${AWS_REGION}"
echo ""

# =============================================================================
# STEP 1 — S3 Bucket
# =============================================================================
log_info "Step 1/6: Creating S3 state bucket..."

if aws s3api head-bucket --bucket "${S3_BUCKET}" --region "${AWS_REGION}" 2>/dev/null; then
  log_warn "Bucket '${S3_BUCKET}' already exists — skipping creation."
else
  aws s3api create-bucket \
    --bucket "${S3_BUCKET}" \
    --region "${AWS_REGION}" \
    --create-bucket-configuration LocationConstraint="${AWS_REGION}"
  log_success "Bucket created: s3://${S3_BUCKET}"
fi

# =============================================================================
# STEP 2 — Versioning
# Retains every state file version. Critical: allows rollback if a bad apply
# corrupts the state, or if a teammate accidentally runs terraform destroy.
# =============================================================================
log_info "Step 2/6: Enabling versioning..."
aws s3api put-bucket-versioning \
  --bucket "${S3_BUCKET}" \
  --versioning-configuration Status=Enabled
log_success "Versioning enabled."

# =============================================================================
# STEP 3 — Server-side encryption (AES-256 / aws:kms)
# State files contain resource IDs and sensitive output values (endpoints,
# ARNs). Encryption at rest is a Saudi NCA ECC-1 requirement.
# =============================================================================
log_info "Step 3/6: Enabling server-side encryption (AES-256)..."
aws s3api put-bucket-encryption \
  --bucket "${S3_BUCKET}" \
  --server-side-encryption-configuration '{
    "Rules": [{
      "ApplyServerSideEncryptionByDefault": {
        "SSEAlgorithm": "AES256"
      },
      "BucketKeyEnabled": true
    }]
  }'
log_success "Server-side encryption enabled."

# =============================================================================
# STEP 4 — Block all public access
# State files must NEVER be publicly readable — they expose resource IDs,
# endpoint hostnames, and IAM role ARNs.
# =============================================================================
log_info "Step 4/6: Blocking all public access..."
aws s3api put-public-access-block \
  --bucket "${S3_BUCKET}" \
  --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
log_success "Public access blocked."

# =============================================================================
# STEP 5 — Bucket lifecycle policy
# Expire non-current (old) state versions after 90 days.
# Prevents accumulating years of state snapshots and paying for the storage.
# =============================================================================
log_info "Step 5/6: Setting lifecycle policy (expire old versions after 90 days)..."
aws s3api put-bucket-lifecycle-configuration \
  --bucket "${S3_BUCKET}" \
  --lifecycle-configuration '{
    "Rules": [{
      "ID": "expire-old-state-versions",
      "Status": "Enabled",
      "NoncurrentVersionExpiration": { "NoncurrentDays": 90 },
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    }]
  }'
log_success "Lifecycle policy applied."

# =============================================================================
# STEP 6 — DynamoDB locking table
# Prevents two engineers (or two CI runs) from running terraform apply
# simultaneously. Lock is acquired before plan and released after apply.
# =============================================================================
log_info "Step 6/6: Creating DynamoDB lock table..."

if aws dynamodb describe-table \
     --table-name "${DYNAMODB_TABLE}" \
     --region "${AWS_REGION}" &>/dev/null; then
  log_warn "DynamoDB table '${DYNAMODB_TABLE}' already exists — skipping."
else
  aws dynamodb create-table \
    --table-name "${DYNAMODB_TABLE}" \
    --attribute-definitions AttributeName=LockID,AttributeType=S \
    --key-schema AttributeName=LockID,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --region "${AWS_REGION}"

  log_info "Waiting for DynamoDB table to become ACTIVE..."
  aws dynamodb wait table-exists \
    --table-name "${DYNAMODB_TABLE}" \
    --region "${AWS_REGION}"

  log_success "DynamoDB table created: ${DYNAMODB_TABLE}"
fi

# =============================================================================
# DONE — print next steps
# =============================================================================
echo ""
echo "════════════════════════════════════════════════════════════"
echo "  State backend ready."
echo ""
echo "  S3 bucket : ${S3_BUCKET}"
echo "  DynamoDB  : ${DYNAMODB_TABLE}"
echo ""
echo "  Next: update the backend block in infrastructure/main.tf:"
echo "    bucket = \"${S3_BUCKET}\""
echo ""
echo "  Then run:"
echo "    cd infrastructure"
echo "    make init"
echo "════════════════════════════════════════════════════════════"
