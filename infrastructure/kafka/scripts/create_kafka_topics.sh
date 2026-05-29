#!/usr/bin/env bash
# =============================================================================
# PCS Port Community System — Kafka Topic Provisioning Script
#
# Creates all PCS Kafka topics on an MSK cluster after Terraform deployment.
# Must be run from inside the VPC (e.g., a bastion host or ECS task in a
# private subnet) because MSK brokers are not publicly accessible.
#
# Prerequisites:
#   - AWS CLI v2 configured with credentials for me-south-1
#   - jq        (sudo apt-get install jq  OR  sudo yum install jq)
#   - Kafka CLI tools (kafka-topics.sh) from the Kafka 3.6.0 binary distribution
#     Download: https://kafka.apache.org/downloads  → Scala 2.13 binary
#
# Usage:
#   ./create_kafka_topics.sh [--cluster-name pcs-kafka] [--region me-south-1] [--dry-run]
#
# Examples:
#   ./create_kafka_topics.sh
#   ./create_kafka_topics.sh --cluster-name pcs-kafka --region me-south-1
#   ./create_kafka_topics.sh --dry-run     # Show commands without executing
# =============================================================================

set -euo pipefail

# ── Defaults ─────────────────────────────────────────────────────────────────
CLUSTER_NAME="pcs-kafka"
AWS_REGION="me-south-1"
KAFKA_HOME="${KAFKA_HOME:-/opt/kafka}"
TOPICS_CONFIG="$(dirname "$0")/../topics_config.json"
JAAS_CONFIG_FILE="/tmp/pcs_kafka_jaas.conf"
CLIENT_CONFIG_FILE="/tmp/pcs_kafka_client.properties"
DRY_RUN=false
LOG_PREFIX="[PCS-KAFKA]"

# ── Colour output ─────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; NC='\033[0m'

log_info()    { echo -e "${BLUE}${LOG_PREFIX} INFO${NC}  $*"; }
log_success() { echo -e "${GREEN}${LOG_PREFIX} OK${NC}    $*"; }
log_warn()    { echo -e "${YELLOW}${LOG_PREFIX} WARN${NC}  $*"; }
log_error()   { echo -e "${RED}${LOG_PREFIX} ERROR${NC} $*" >&2; }

# ── Argument parsing ──────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --cluster-name) CLUSTER_NAME="$2"; shift 2 ;;
    --region)       AWS_REGION="$2";   shift 2 ;;
    --dry-run)      DRY_RUN=true;      shift   ;;
    --help|-h)
      grep '^#' "$0" | grep -v '^#!/' | sed 's/^# \?//'
      exit 0
      ;;
    *) log_error "Unknown argument: $1"; exit 1 ;;
  esac
done

# ── Validation ────────────────────────────────────────────────────────────────
check_prerequisites() {
  log_info "Checking prerequisites..."
  local missing=()

  command -v aws  >/dev/null 2>&1 || missing+=("aws-cli")
  command -v jq   >/dev/null 2>&1 || missing+=("jq")
  command -v java >/dev/null 2>&1 || missing+=("java")

  if [[ ! -f "${KAFKA_HOME}/bin/kafka-topics.sh" ]]; then
    missing+=("kafka-cli (expected at ${KAFKA_HOME}/bin/kafka-topics.sh)")
  fi

  if [[ ! -f "${TOPICS_CONFIG}" ]]; then
    log_error "topics_config.json not found at: ${TOPICS_CONFIG}"
    exit 1
  fi

  if [[ ${#missing[@]} -gt 0 ]]; then
    log_error "Missing required tools: ${missing[*]}"
    log_error "Install missing tools, then set KAFKA_HOME=/path/to/kafka and re-run."
    exit 1
  fi

  log_success "All prerequisites satisfied."
}

# ── Retrieve MSK bootstrap brokers from AWS ───────────────────────────────────
get_bootstrap_brokers() {
  log_info "Fetching MSK bootstrap brokers for cluster: ${CLUSTER_NAME} in ${AWS_REGION}..."

  local cluster_arn
  cluster_arn=$(aws kafka list-clusters \
    --cluster-name-filter "${CLUSTER_NAME}" \
    --region "${AWS_REGION}" \
    --query 'ClusterInfoList[0].ClusterArn' \
    --output text)

  if [[ -z "${cluster_arn}" || "${cluster_arn}" == "None" ]]; then
    log_error "Cluster '${CLUSTER_NAME}' not found in ${AWS_REGION}."
    log_error "Verify the cluster name and that you are running from inside the VPC."
    exit 1
  fi

  log_info "Cluster ARN: ${cluster_arn}"

  # Get SASL/SCRAM bootstrap brokers (port 9096)
  BOOTSTRAP_BROKERS=$(aws kafka get-bootstrap-brokers \
    --cluster-arn "${cluster_arn}" \
    --region "${AWS_REGION}" \
    --query 'BootstrapBrokerStringSaslScram' \
    --output text)

  if [[ -z "${BOOTSTRAP_BROKERS}" || "${BOOTSTRAP_BROKERS}" == "None" ]]; then
    log_error "SASL/SCRAM bootstrap brokers not available. Is SASL/SCRAM enabled on the cluster?"
    exit 1
  fi

  log_success "Bootstrap brokers: ${BOOTSTRAP_BROKERS}"
}

# ── Retrieve SASL/SCRAM credentials from Secrets Manager ─────────────────────
get_kafka_credentials() {
  log_info "Retrieving SASL/SCRAM credentials from Secrets Manager..."

  local secret_name="AmazonMSK_pcs_kafka_user"
  local secret_value

  secret_value=$(aws secretsmanager get-secret-value \
    --secret-id "${secret_name}" \
    --region "${AWS_REGION}" \
    --query SecretString \
    --output text)

  KAFKA_USERNAME=$(echo "${secret_value}" | jq -r '.username')
  KAFKA_PASSWORD=$(echo "${secret_value}" | jq -r '.password')

  if [[ -z "${KAFKA_USERNAME}" || -z "${KAFKA_PASSWORD}" ]]; then
    log_error "Could not parse username/password from secret '${secret_name}'."
    exit 1
  fi

  log_success "Credentials retrieved for user: ${KAFKA_USERNAME}"
}

# ── Write JAAS and client config files ────────────────────────────────────────
write_client_config() {
  log_info "Writing Kafka client configuration files..."

  # JAAS config for SASL/SCRAM authentication
  cat > "${JAAS_CONFIG_FILE}" <<EOF
KafkaClient {
  org.apache.kafka.common.security.scram.ScramLoginModule required
  username="${KAFKA_USERNAME}"
  password="${KAFKA_PASSWORD}";
};
EOF

  # Client properties — TLS + SASL/SCRAM
  cat > "${CLIENT_CONFIG_FILE}" <<EOF
security.protocol=SASL_SSL
sasl.mechanism=SCRAM-SHA-512
sasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required username="${KAFKA_USERNAME}" password="${KAFKA_PASSWORD}";
ssl.truststore.location=/etc/ssl/certs/ca-certificates.crt
EOF

  chmod 600 "${JAAS_CONFIG_FILE}" "${CLIENT_CONFIG_FILE}"
  log_success "Client config written to ${CLIENT_CONFIG_FILE}"
}

# ── Create a single topic ─────────────────────────────────────────────────────
create_topic() {
  local topic_name="$1"
  local partitions="$2"
  local replication_factor="$3"
  local config_string="$4"

  log_info "Creating topic: ${topic_name} (${partitions} partitions, RF=${replication_factor})"

  # Check if topic already exists
  if "${KAFKA_HOME}/bin/kafka-topics.sh" \
      --bootstrap-server "${BOOTSTRAP_BROKERS}" \
      --command-config "${CLIENT_CONFIG_FILE}" \
      --list 2>/dev/null | grep -qx "${topic_name}"; then
    log_warn "Topic '${topic_name}' already exists — skipping creation."
    return 0
  fi

  local cmd=(
    "${KAFKA_HOME}/bin/kafka-topics.sh"
    --bootstrap-server "${BOOTSTRAP_BROKERS}"
    --command-config "${CLIENT_CONFIG_FILE}"
    --create
    --topic "${topic_name}"
    --partitions "${partitions}"
    --replication-factor "${replication_factor}"
  )

  # Append --config key=value pairs
  if [[ -n "${config_string}" ]]; then
    while IFS= read -r cfg_pair; do
      [[ -z "${cfg_pair}" ]] && continue
      cmd+=(--config "${cfg_pair}")
    done <<< "${config_string}"
  fi

  if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY RUN] Would execute: ${cmd[*]}"
    return 0
  fi

  if "${cmd[@]}"; then
    log_success "Created topic: ${topic_name}"
  else
    log_error "Failed to create topic: ${topic_name}"
    return 1
  fi
}

# ── Convert JSON config object to key=value lines ─────────────────────────────
json_config_to_string() {
  local json_obj="$1"
  echo "${json_obj}" | jq -r 'to_entries[] | "\(.key)=\(.value)"'
}

# ── Main ──────────────────────────────────────────────────────────────────────
main() {
  echo ""
  echo "════════════════════════════════════════════════════════"
  echo "  PCS Port Community System — Kafka Topic Provisioning  "
  echo "  Cluster: ${CLUSTER_NAME} | Region: ${AWS_REGION}      "
  [[ "${DRY_RUN}" == "true" ]] && echo "  MODE: DRY RUN (no changes will be made)              "
  echo "════════════════════════════════════════════════════════"
  echo ""

  check_prerequisites
  get_bootstrap_brokers
  get_kafka_credentials
  write_client_config

  # ── Read and iterate over topics from topics_config.json ─────────────────
  local topic_count
  topic_count=$(jq '.topics | length' "${TOPICS_CONFIG}")
  log_info "Found ${topic_count} topics to provision from topics_config.json"
  echo ""

  local success_count=0
  local skip_count=0
  local fail_count=0

  for i in $(seq 0 $((topic_count - 1))); do
    local topic_obj
    topic_obj=$(jq ".topics[$i]" "${TOPICS_CONFIG}")

    local name partitions rf purpose
    name=$(echo "${topic_obj}"       | jq -r '.name')
    partitions=$(echo "${topic_obj}" | jq -r '.partitions')
    rf=$(echo "${topic_obj}"         | jq -r '.replication_factor')
    purpose=$(echo "${topic_obj}"    | jq -r '.purpose')
    config_json=$(echo "${topic_obj}" | jq -r '.config // {}')
    config_string=$(json_config_to_string "${config_json}")

    echo "──────────────────────────────────────────────────────"
    log_info "Topic $((i+1))/${topic_count}: ${name}"
    log_info "  Purpose: ${purpose}"

    if create_topic "${name}" "${partitions}" "${rf}" "${config_string}"; then
      (( success_count++ )) || true
    else
      (( fail_count++ )) || true
    fi
  done

  # ── Clean up credential files ─────────────────────────────────────────────
  rm -f "${JAAS_CONFIG_FILE}" "${CLIENT_CONFIG_FILE}"
  log_info "Cleaned up temporary credential files."

  # ── Summary ───────────────────────────────────────────────────────────────
  echo ""
  echo "════════════════════════════════════════════════════════"
  echo "  Topic provisioning complete"
  echo "  Created:  ${success_count}"
  echo "  Skipped:  ${skip_count}  (already existed)"
  echo "  Failed:   ${fail_count}"
  echo "════════════════════════════════════════════════════════"

  if [[ "${fail_count}" -gt 0 ]]; then
    log_error "Some topics failed to create. Review the output above."
    exit 1
  fi

  # ── Verification: list all topics ─────────────────────────────────────────
  if [[ "${DRY_RUN}" == "false" ]]; then
    echo ""
    log_info "Verifying — listing all topics on cluster:"
    # Recreate client config (was deleted above) for the verification step
    cat > "${CLIENT_CONFIG_FILE}" <<EOF
security.protocol=SASL_SSL
sasl.mechanism=SCRAM-SHA-512
sasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required username="${KAFKA_USERNAME}" password="${KAFKA_PASSWORD}";
ssl.truststore.location=/etc/ssl/certs/ca-certificates.crt
EOF
    "${KAFKA_HOME}/bin/kafka-topics.sh" \
      --bootstrap-server "${BOOTSTRAP_BROKERS}" \
      --command-config "${CLIENT_CONFIG_FILE}" \
      --list | grep -v "^__" | sort  # Filter internal __ topics

    rm -f "${CLIENT_CONFIG_FILE}"
  fi
}

main "$@"
