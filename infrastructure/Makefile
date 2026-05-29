# =============================================================================
# PCS Port Community System — Terraform Makefile
# Run all commands from the infrastructure/ directory.
# =============================================================================

TFVARS        := terraform.tfvars
PLAN_FILE     := tfplan
REGION        := me-south-1
OUTPUT_DIR    := ../backend/config
OUTPUT_FILE   := $(OUTPUT_DIR)/infra_output.json

# Colours
GREEN  := \033[0;32m
YELLOW := \033[1;33m
RED    := \033[0;31m
BLUE   := \033[0;34m
RESET  := \033[0m

.PHONY: help bootstrap init validate plan apply destroy output fmt lint clean

# ── Default target ─────────────────────────────────────────────────────────────
help:
	@echo ""
	@echo "$(BLUE)PCS Infrastructure — Terraform Commands$(RESET)"
	@echo "──────────────────────────────────────────────────────────"
	@echo "  $(GREEN)make bootstrap$(RESET)  Create S3 state bucket + DynamoDB lock table (run once)"
	@echo "  $(GREEN)make init$(RESET)       Initialise Terraform, download providers, configure backend"
	@echo "  $(GREEN)make validate$(RESET)   Validate configuration syntax without connecting to AWS"
	@echo "  $(GREEN)make fmt$(RESET)        Auto-format all .tf files"
	@echo "  $(GREEN)make lint$(RESET)       Run tflint checks (requires tflint installed)"
	@echo "  $(GREEN)make plan$(RESET)       Generate and save an execution plan ($(PLAN_FILE))"
	@echo "  $(GREEN)make apply$(RESET)      Apply the saved plan — provisions real AWS resources"
	@echo "  $(GREEN)make destroy$(RESET)    Destroy ALL infrastructure (asks for confirmation)"
	@echo "  $(GREEN)make output$(RESET)     Write all outputs to $(OUTPUT_FILE)"
	@echo "  $(GREEN)make clean$(RESET)      Remove local Terraform cache and plan files"
	@echo ""
	@echo "  $(YELLOW)Typical first-time flow:$(RESET)"
	@echo "  1. make bootstrap   ← one-time only"
	@echo "  2. Edit main.tf backend block with your bucket name"
	@echo "  3. make init"
	@echo "  4. make plan"
	@echo "  5. make apply"
	@echo "  6. make output"
	@echo ""

# ── Bootstrap — run once before terraform init ─────────────────────────────────
bootstrap:
	@echo "$(BLUE)[PCS]$(RESET) Creating S3 state backend and DynamoDB lock table..."
	@chmod +x scripts/bootstrap_state_backend.sh
	@bash scripts/bootstrap_state_backend.sh

# ── Init ───────────────────────────────────────────────────────────────────────
init:
	@echo "$(BLUE)[PCS]$(RESET) Initialising Terraform..."
	@terraform init \
		-upgrade \
		-backend-config="region=$(REGION)"
	@echo "$(GREEN)[PCS] Init complete.$(RESET)"

# ── Validate ───────────────────────────────────────────────────────────────────
validate: _require_init
	@echo "$(BLUE)[PCS]$(RESET) Validating configuration..."
	@terraform validate
	@echo "$(GREEN)[PCS] Validation passed.$(RESET)"

# ── Format ─────────────────────────────────────────────────────────────────────
fmt:
	@echo "$(BLUE)[PCS]$(RESET) Formatting all .tf files..."
	@terraform fmt -recursive
	@echo "$(GREEN)[PCS] Formatting complete.$(RESET)"

# ── Lint (optional — requires tflint) ─────────────────────────────────────────
lint: _require_init
	@command -v tflint >/dev/null 2>&1 || \
		{ echo "$(YELLOW)[PCS] tflint not installed — skipping. Install: https://github.com/terraform-linters/tflint$(RESET)"; exit 0; }
	@echo "$(BLUE)[PCS]$(RESET) Running tflint..."
	@tflint --recursive
	@echo "$(GREEN)[PCS] Lint passed.$(RESET)"

# ── Plan ───────────────────────────────────────────────────────────────────────
# Saves plan to a file so apply uses exactly what was reviewed — no drift
# between plan and apply.
plan: _require_init _require_tfvars
	@echo "$(BLUE)[PCS]$(RESET) Generating execution plan..."
	@terraform plan \
		-var-file="$(TFVARS)" \
		-out="$(PLAN_FILE)" \
		-detailed-exitcode; \
	EXIT=$$?; \
	if [ $$EXIT -eq 0 ]; then \
		echo "$(YELLOW)[PCS] No changes. Infrastructure is up to date.$(RESET)"; \
	elif [ $$EXIT -eq 2 ]; then \
		echo "$(GREEN)[PCS] Plan saved to $(PLAN_FILE). Review above, then run: make apply$(RESET)"; \
	else \
		echo "$(RED)[PCS] Plan failed.$(RESET)"; exit $$EXIT; \
	fi

# ── Apply ──────────────────────────────────────────────────────────────────────
# Applies only the saved plan — never runs a fresh plan at apply time.
# This guarantees what you reviewed is exactly what gets deployed.
apply: _require_plan
	@echo "$(BLUE)[PCS]$(RESET) Applying Terraform plan..."
	@echo "$(YELLOW)[PCS] This will provision real AWS resources and incur cost.$(RESET)"
	@terraform apply "$(PLAN_FILE)"
	@rm -f "$(PLAN_FILE)"
	@echo "$(GREEN)[PCS] Apply complete. Run 'make output' to export endpoints.$(RESET)"

# ── Destroy ────────────────────────────────────────────────────────────────────
# Double confirmation required — a port's infrastructure must never be
# destroyed accidentally.
destroy: _require_init _require_tfvars
	@echo ""
	@echo "$(RED)══════════════════════════════════════════════════════════$(RESET)"
	@echo "$(RED)  WARNING: This will DESTROY the entire PCS infrastructure.$(RESET)"
	@echo "$(RED)  RDS, Redis, Kafka, VPC — everything will be deleted.$(RESET)"
	@echo "$(RED)  RDS deletion protection is enabled — you must disable it$(RESET)"
	@echo "$(RED)  manually in main.tf (lifecycle.prevent_destroy) first.$(RESET)"
	@echo "$(RED)══════════════════════════════════════════════════════════$(RESET)"
	@echo ""
	@read -p "Type the environment name to confirm [production/staging/development]: " ENV; \
	if [ "$$ENV" != "production" ] && [ "$$ENV" != "staging" ] && [ "$$ENV" != "development" ]; then \
		echo "$(RED)[PCS] Aborted — environment name did not match.$(RESET)"; \
		exit 1; \
	fi
	@read -p "Type 'destroy' to confirm you want to proceed: " CONFIRM; \
	if [ "$$CONFIRM" != "destroy" ]; then \
		echo "$(RED)[PCS] Aborted.$(RESET)"; \
		exit 1; \
	fi
	@echo "$(RED)[PCS] Destroying infrastructure...$(RESET)"
	@terraform destroy -var-file="$(TFVARS)"

# ── Output ─────────────────────────────────────────────────────────────────────
# Writes all infrastructure endpoint values to backend/config/infra_output.json.
# FastAPI reads this file to build its DATABASE_URL, REDIS_URL, and Kafka config
# at startup. Sensitive outputs (secret ARNs) are included — protect this file.
output: _require_init
	@echo "$(BLUE)[PCS]$(RESET) Exporting infrastructure outputs..."
	@mkdir -p "$(OUTPUT_DIR)"
	@terraform output -json > "$(OUTPUT_FILE)"
	@echo "$(GREEN)[PCS] Outputs written to: $(OUTPUT_FILE)$(RESET)"
	@echo ""
	@echo "$(YELLOW)  Key values for immediate action:$(RESET)"
	@terraform output -json | python3 -c "\
import json, sys; \
data = json.load(sys.stdin); \
print('  NAT IP (whitelist with ZATCA + AIS):', data.get('nat_gateway_public_ip', {}).get('value', 'N/A')); \
print('  RDS endpoint  :', data.get('rds_endpoint', {}).get('value', 'N/A').split(':')[0]); \
print('  Redis endpoint:', data.get('redis_endpoint', {}).get('value', 'N/A')); \
print('  Kafka brokers :', data.get('kafka_bootstrap_brokers', {}).get('value', 'N/A')[:60] + '...'); \
" 2>/dev/null || terraform output deployment_summary
	@echo ""

# ── Clean ──────────────────────────────────────────────────────────────────────
clean:
	@echo "$(BLUE)[PCS]$(RESET) Cleaning local Terraform cache..."
	@rm -rf .terraform .terraform.lock.hcl "$(PLAN_FILE)"
	@find . -name "*.tfplan" -delete
	@echo "$(GREEN)[PCS] Clean complete. Run 'make init' before next plan.$(RESET)"

# ── Internal guards ────────────────────────────────────────────────────────────
_require_init:
	@test -d .terraform || \
		{ echo "$(RED)[PCS] Terraform not initialised. Run: make init$(RESET)"; exit 1; }

_require_tfvars:
	@test -f "$(TFVARS)" || \
		{ echo "$(RED)[PCS] $(TFVARS) not found. Copy terraform.tfvars.example or create it.$(RESET)"; exit 1; }

_require_plan:
	@test -f "$(PLAN_FILE)" || \
		{ echo "$(RED)[PCS] No saved plan found. Run: make plan$(RESET)"; exit 1; }
