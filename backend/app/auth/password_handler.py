"""Password hashing and strength validation.

Uses passlib's CryptContext so the hashing scheme can be upgraded transparently
(e.g., bcrypt → argon2) in a future migration without breaking existing hashes.
"""

from __future__ import annotations

import re

from passlib.context import CryptContext

# Cost factor 12: ~250 ms on modern hardware — slow enough to resist
# brute-force, fast enough to not degrade login UX.
_pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)

# Port system password rules — balances security with usability for
# operations staff who log in on shift using shared terminals.
_RULES = [
    (r".{10,}",        "at least 10 characters"),
    (r"[A-Z]",         "at least one uppercase letter"),
    (r"\d",            "at least one number"),
    (r'[!@#$%^&*()\-_=+\[\]{};:\'",.<>/?\\|`~]', "at least one special character"),
]


def hash_password(plain_password: str) -> str:
    """Return a bcrypt digest of *plain_password*.

    Never store the plain text; call ``verify_password`` to validate.
    """
    return _pwd_ctx.hash(plain_password)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if *plain* matches the stored *hashed* digest."""
    return _pwd_ctx.verify(plain, hashed)


def validate_password_strength(password: str) -> None:
    """Raise ``ValueError`` if *password* does not meet the port system policy.

    Policy:
    - Minimum 10 characters
    - At least one uppercase letter
    - At least one numeric digit
    - At least one special character

    Raises:
        ValueError: with a message listing all violated rules.
    """
    violations = [
        message
        for pattern, message in _RULES
        if not re.search(pattern, password)
    ]
    if violations:
        raise ValueError(
            "Password does not meet the security policy. "
            "Required: " + ", ".join(violations) + ". "
            "كلمة المرور لا تستوفي متطلبات الأمان"
        )
