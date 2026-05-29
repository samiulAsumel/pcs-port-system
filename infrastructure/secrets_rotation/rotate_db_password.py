"""AWS Secrets Manager rotation Lambda — RDS PostgreSQL password.

Deploy with:
    aws lambda create-function \
      --function-name pcs-rotate-db-password \
      --runtime python3.12 \
      --role arn:aws:iam::<ACCOUNT>:role/pcs-secrets-rotation \
      --handler rotate_db_password.lambda_handler \
      --timeout 30

Then enable automatic rotation:
    aws secretsmanager rotate-secret \
      --secret-id pcs/production/database-url \
      --rotation-lambda-arn <LAMBDA_ARN> \
      --rotation-rules AutomaticallyAfterDays=30

Rotation strategy: AWS "single user" rotation.
  1. createSecret  — generate a new random password, store it as AWSPENDING
  2. setSecret     — apply the new password to the RDS instance via psycopg2
  3. testSecret    — open a connection with the AWSPENDING credentials; fail if it fails
  4. finishSecret  — promote AWSPENDING → AWSCURRENT; demote old secret to AWSPREVIOUS

IAM permissions required on the rotation role:
  - secretsmanager:GetSecretValue
  - secretsmanager:PutSecretValue
  - secretsmanager:DescribeSecret
  - secretsmanager:UpdateSecretVersionStage
  - rds-db:connect  (for IAM auth, if used)
  - VPC access to the RDS security group

The secret JSON format expected in Secrets Manager:
  {
    "username": "pcs_app",
    "password": "<current password>",
    "engine":   "postgres",
    "host":     "<rds-endpoint>",
    "port":     5432,
    "dbname":   "pcs_core"
  }
"""

from __future__ import annotations

import json
import logging
import secrets
import string

import boto3
import psycopg2

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_SM = boto3.client("secretsmanager")

# Password policy: 32 chars, upper+lower+digit+special, no ambiguous characters
_ALPHABET = (
    string.ascii_uppercase
    + string.ascii_lowercase
    + string.digits
    + "!@#$%^&*"
)
_PASSWORD_LENGTH = 32


def _generate_password() -> str:
    """Generate a cryptographically secure password meeting the RDS policy."""
    while True:
        pwd = "".join(secrets.choice(_ALPHABET) for _ in range(_PASSWORD_LENGTH))
        # Ensure at least one character from each required class
        if (
            any(c.isupper() for c in pwd)
            and any(c.islower() for c in pwd)
            and any(c.isdigit() for c in pwd)
            and any(c in "!@#$%^&*" for c in pwd)
        ):
            return pwd


def _get_secret(secret_id: str, stage: str = "AWSCURRENT") -> dict:
    """Fetch and parse a Secrets Manager secret."""
    response = _SM.get_secret_value(SecretId=secret_id, VersionStage=stage)
    return json.loads(response["SecretString"])


def _connect(secret: dict) -> psycopg2.extensions.connection:
    """Open a psycopg2 connection using the credentials in secret."""
    return psycopg2.connect(
        host=secret["host"],
        port=secret["port"],
        dbname=secret["dbname"],
        user=secret["username"],
        password=secret["password"],
        connect_timeout=10,
        sslmode="require",     # enforce TLS; RDS rejects non-SSL in our parameter group
    )


# ── Rotation step handlers ────────────────────────────────────────────────────

def create_secret(secret_id: str, token: str) -> None:
    """Step 1: Generate a new password and store it as AWSPENDING."""
    try:
        _SM.get_secret_value(SecretId=secret_id, VersionStage="AWSPENDING")
        logger.info("AWSPENDING already exists — skipping creation")
        return
    except _SM.exceptions.ResourceNotFoundException:
        pass

    current = _get_secret(secret_id, "AWSCURRENT")
    new_secret = {**current, "password": _generate_password()}

    _SM.put_secret_value(
        SecretId=secret_id,
        ClientRequestToken=token,
        SecretString=json.dumps(new_secret),
        VersionStages=["AWSPENDING"],
    )
    logger.info("Created AWSPENDING version for %s", secret_id)


def set_secret(secret_id: str, token: str) -> None:
    """Step 2: Apply the AWSPENDING password to the RDS instance.

    We connect with the current (AWSCURRENT) credentials and run
    ALTER USER to set the new password.  This is the only step that
    touches the live database.
    """
    pending = _get_secret(secret_id, "AWSPENDING")
    current = _get_secret(secret_id, "AWSCURRENT")

    # Skip if the pending password is already applied (idempotent retry)
    try:
        conn = _connect(pending)
        conn.close()
        logger.info("Pending credentials already valid — skipping ALTER USER")
        return
    except psycopg2.OperationalError:
        pass

    # Apply the new password via the current admin connection
    # Using parameterized query is not possible for DDL statements like
    # ALTER USER, so we use psycopg2's sql module to safely quote the identifier.
    from psycopg2 import sql as pgsql

    conn = _connect(current)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(
                pgsql.SQL("ALTER USER {} WITH PASSWORD %s").format(
                    pgsql.Identifier(pending["username"])
                ),
                (pending["password"],),
            )
        logger.info("ALTER USER applied for %s", pending["username"])
    finally:
        conn.close()


def test_secret(secret_id: str, token: str) -> None:
    """Step 3: Verify the AWSPENDING credentials work against RDS."""
    pending = _get_secret(secret_id, "AWSPENDING")
    conn = _connect(pending)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        logger.info("AWSPENDING credentials verified successfully")
    finally:
        conn.close()


def finish_secret(secret_id: str, token: str) -> None:
    """Step 4: Promote AWSPENDING → AWSCURRENT."""
    metadata = _SM.describe_secret(SecretId=secret_id)
    current_version = next(
        v for v, stages in metadata["VersionIdsToStages"].items()
        if "AWSCURRENT" in stages
    )

    if current_version == token:
        logger.info("Token already AWSCURRENT — nothing to do")
        return

    _SM.update_secret_version_stage(
        SecretId=secret_id,
        VersionStage="AWSCURRENT",
        MoveToVersionId=token,
        RemoveFromVersionId=current_version,
    )
    logger.info(
        "Rotated %s: %s → %s", secret_id, current_version[:8], token[:8]
    )


# ── Lambda entrypoint ─────────────────────────────────────────────────────────

def lambda_handler(event: dict, context: object) -> None:
    secret_id = event["SecretId"]
    token     = event["ClientRequestToken"]
    step      = event["Step"]

    metadata = _SM.describe_secret(SecretId=secret_id)
    if not metadata.get("RotationEnabled"):
        raise ValueError(f"Rotation is not enabled for {secret_id}")

    version_stages = metadata["VersionIdsToStages"].get(token, [])
    if "AWSCURRENT" in version_stages:
        logger.info("Token %s is already AWSCURRENT — nothing to do", token[:8])
        return
    if "AWSPENDING" not in version_stages:
        raise ValueError(f"Token {token[:8]} is not AWSPENDING for {secret_id}")

    handlers = {
        "createSecret": create_secret,
        "setSecret":    set_secret,
        "testSecret":   test_secret,
        "finishSecret": finish_secret,
    }
    handler = handlers.get(step)
    if handler is None:
        raise ValueError(f"Unknown rotation step: {step}")

    handler(secret_id, token)
