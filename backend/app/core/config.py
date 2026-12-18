import os
import re
from functools import lru_cache
from typing import Literal
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr, field_validator
from pathlib import Path

class DatabaseNameConfigError(ValueError):
    """DB_NAME is missing, blank or ambiguous. Raised before any engine or connection exists."""


class ServiceAuthModeConfigError(RuntimeError):
    """BOOKING_SERVICE_AUTH_MODE=audit outside development. Raised at startup, before any connection."""


class CorsConfigError(ValueError):
    """A CORS setting is unusable. Raised at startup. Errors name the setting, never the value."""


# scheme://host or scheme://host:port. No wildcard, path, query or trailing slash.
_CORS_ORIGIN = re.compile(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?", re.IGNORECASE)


def _comma_separated(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    app_name: str = "MedMind Booking Backend"
    app_env: str = "development"
    diagnostic_storage_dir: Path = Path(
        "data/diagnostics"
    )

    diagnostic_max_upload_bytes: int = (
        10 * 1024 * 1024
    )

    db_server: str = "localhost"
    # No default: the database must always be chosen explicitly. Use
    # required_db_name, or database_url, which refuse a missing or unusable value.
    db_name: str | None = None
    db_driver: str = "ODBC Driver 18 for SQL Server"
    
    # Use Windows authentication by default.
    db_trusted_connection: bool = True
    db_user: str | None = None
    db_password: str | None = None

    db_encrypt: bool = True
    db_trust_server_certificate: bool = True
    national_id_hash_key: SecretStr | None = None
    national_id_encryption_key: SecretStr | None = None

    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    jwt_access_token_minutes: int = 15

    # Failed staff logins per email before POST /auth/login answers 429
    # (in memory, per backend worker).
    staff_login_max_failures: int = 5
    staff_login_window_minutes: int = 15

    # Trusted gateways allowed to call the AI chat API, as
    # "name=token;name2=token2" (e.g. voice_gateway=...). Unset means the
    # AI chat API rejects every request (fail closed).
    medmind_service_credentials: SecretStr | None = None
    # Rotation overlap only: one extra token per service already listed above,
    # same format and same tenants. Remove after the new token is promoted.
    medmind_service_credentials_next: SecretStr | None = None
    # The Agent -> MCP credential the in-process AI agent sends (and its
    # rotation value). Read here only so no backend service token may equal it.
    mcp_server_token: SecretStr | None = None
    mcp_server_token_next: SecretStr | None = None
    # A chat session expires after this many idle minutes.
    ai_chat_session_idle_minutes: int = 60

    # Caller check on the booking/patient routes the MCP server calls
    # (app/security/booking_auth.py). "enforce" rejects a missing service
    # token. "audit" accepts and logs it, and is allowed only with an explicit
    # APP_ENV=development: anywhere else startup is refused and a missing token
    # is rejected. A token that is present but invalid is rejected in both modes.
    booking_service_auth_mode: Literal["audit", "enforce"] = "enforce"

    # Browser origins allowed by CORS, comma-separated, e.g.
    # "https://app.example.org,http://localhost:3000". Empty means no browser
    # origin is allowed. A wildcard is refused at startup, in all three lists.
    cors_allowed_origins: str = ""
    cors_allowed_methods: str = "GET,POST,PUT,PATCH,DELETE,OPTIONS"
    cors_allowed_headers: str = "Authorization,Content-Type,X-Tenant-ID,Idempotency-Key,X-Request-ID"
    # Only true/false. Staff authentication uses a bearer header, not cookies.
    cors_allow_credentials: bool = False

    # Best-effort Groq warm-up at backend startup (app/main.py). "false"
    # skips only that call (no planner change); only "true"/"false" accepted.
    qwen_planner_warmup: bool = True

    # Doctor verification rollout gate (DOCTOR_VERIFICATION_ENFORCED). When
    # true, only verified (and active) doctors are listed, expose slots and
    # can be booked; false (the default) keeps the active-only behavior until
    # the doctor status review is approved. Only "true"/"false" accepted.
    doctor_verification_enforced: bool = False

    # Platform administrators (comma-separated staff login e-mails). Only these
    # accounts may call the cross-provider /admin/providers routes. Empty or
    # unset means nobody can (fail closed). The e-mail is read from the
    # database account, never from the token.
    platform_admin_emails: str = ""

    # Outbound calls (app/services/outbound_call_service.py).
    outbound_call_max_attempts: int = 3
    outbound_call_retry_minutes: int = 30

    # ---------------------------------------------------------------- P0.1 identity
    # Asymmetric signing (RS256 / ES256) with key rotation. When JWT_ALGORITHM is
    # RS256 or ES256, JWT_SIGNING_KEY_PEM (private key) and JWT_SIGNING_KEY_ID are
    # required; JWT_PREVIOUS_PUBLIC_KEYS lists "kid=/path/public.pem" pairs
    # (comma-separated) still accepted for verification during a rotation.
    # HS256 with JWT_SECRET_KEY stays supported for existing deployments.
    jwt_signing_key_pem: SecretStr | None = None
    jwt_signing_key_id: str | None = None
    jwt_previous_public_keys: str = ""
    jwt_issuer: str = "medmind"
    # Sessions and refresh tokens (rotation with reuse detection).
    staff_session_max_hours: int = 12
    patient_session_max_days: int = 30
    refresh_token_hours: int = 12
    # MFA (TOTP). "enrolled": accounts with a confirmed factor must use it (transitional
    # default). "required": the roles below cannot reach staff APIs without MFA.
    mfa_enforcement: Literal["enrolled", "required"] = "enrolled"
    # super_admin = platform administrators (owner decision OD-CN-02 lists them with the clinical roles).
    mfa_required_roles: str = "provider_admin,doctor,lab_staff,super_admin"
    mfa_encryption_key: SecretStr | None = None
    # Patient identity: blind-index and encryption keys for contacts and identifiers
    # (defaults to the national-ID keys when unset).
    contact_hash_key: SecretStr | None = None
    contact_encryption_key: SecretStr | None = None
    verification_code_minutes: int = 10
    # Minimum seconds between two codes for the same account and purpose (anti-abuse; 0 disables).
    verification_resend_cooldown_seconds: int = 60
    # A notification still "sending", or a background job still "running", after this many seconds
    # is treated as abandoned by a crashed worker and retried (engineering default, adjustable).
    stale_job_seconds: int = 900
    # Owner decision (identity proofing for the portal): whether a one-time code sent to the
    # phone number ALREADY ON the patient record, together with the national ID, is enough to
    # mark the portal account identity_verified. Default false: identity_verified needs an
    # in-person check recorded by front-desk staff.
    patient_identity_otp_counts_as_verified: bool = False
    patient_login_max_failures: int = 5
    patient_login_lock_minutes: int = 15
    # Invitations: "email" delivers through the email channel; "response" returns the
    # one-time token to the inviter once (development and controlled onboarding only).
    invitation_delivery_mode: Literal["email", "response"] = "email"
    invitation_valid_hours: int = 72
    # NC-2 transition (owner decision pending, WP-0 §9): "assigned_only" restricts
    # receptionists and lab staff to their assigned branches and treats unassigned
    # ones as having none; "legacy_unassigned" keeps provider-wide reads for staff
    # with no assignment row yet. Staff WITH assignments are always restricted.
    staff_branch_scope_mode: Literal["assigned_only", "legacy_unassigned"] = "legacy_unassigned"
    # Break-glass (owner policy values; see docs/clinical_network/OWNER_DECISIONS_REQUIRED.md).
    break_glass_minutes: int = 60
    break_glass_scope: Literal["history_only", "reports_only", "full_record"] = "history_only"

    # ---------------------------------------------------------------- P0.3 reports and files
    # Four-eyes rule: the reviewer who releases must not be the author or submitter.
    report_release_requires_distinct_reviewer: bool = True
    # Report access for the ordering provider after release (days).
    referral_report_grant_days: int = 365
    signed_url_seconds: int = 300
    signed_url_key: SecretStr | None = None
    # Private object storage. "local" keeps files under medical_storage_dir, outside any web root.
    storage_backend: Literal["local"] = "local"
    medical_storage_dir: Path = Path("data/medical_documents")
    # Malware scanning: "clamd" (CLAMD_HOST/CLAMD_PORT) or "disabled" (development only).
    malware_scan_mode: Literal["clamd", "disabled"] = "disabled"
    clamd_host: str = "127.0.0.1"
    clamd_port: int = 3310

    # ---------------------------------------------------------------- P0.4 notifications
    notification_max_attempts: int = 5
    notification_backoff_seconds: int = 60
    # "kind=url" pairs for outbound channels delivered through webhooks (n8n), e.g.
    # "sms=https://...,whatsapp=https://...,email=https://...". Unset = channel unavailable.
    notification_channel_webhooks: str = ""
    notification_webhook_secret: SecretStr | None = None
    # "source=secret" pairs for signed inbound webhooks (HMAC-SHA256).
    inbound_webhook_secrets: SecretStr | None = None
    webhook_tolerance_seconds: int = 300

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",    
    )

    @field_validator("booking_service_auth_mode", mode="before")
    @classmethod
    def _normalize_auth_mode(cls, value: object) -> object:
        # Any other value fails settings loading (fail closed), never "off".
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator(
        "qwen_planner_warmup",
        "doctor_verification_enforced",
        "cors_allow_credentials",
        "report_release_requires_distinct_reviewer",
        "patient_identity_otp_counts_as_verified",
        mode="before",
    )
    @classmethod
    def _strict_bool(cls, value: object) -> object:
        # Only true/false: "1", "yes", "on" or "" fail instead of guessing.
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise ValueError("must be 'true' or 'false'")

    @property
    def mfa_required_role_set(self) -> frozenset[str]:
        return frozenset(_comma_separated(self.mfa_required_roles))

    @staticmethod
    def pairs(value: str) -> dict[str, str]:
        """Parse "a=b,c=d" into a dict (values may contain '=' after the first)."""
        result: dict[str, str] = {}
        for item in _comma_separated(value):
            key, _, rest = item.partition("=")
            if key.strip() and rest.strip():
                result[key.strip()] = rest.strip()
        return result

    @property
    def cors_origin_list(self) -> list[str]:
        origins = _comma_separated(self.cors_allowed_origins)
        if any(not _CORS_ORIGIN.fullmatch(origin) for origin in origins):
            raise CorsConfigError(
                "CORS_ALLOWED_ORIGINS must list full origins such as https://app.example.org: "
                "no wildcard, path or placeholder."
            )
        return origins

    @property
    def cors_method_list(self) -> list[str]:
        methods = _comma_separated(self.cors_allowed_methods)
        if "*" in methods:
            raise CorsConfigError("CORS_ALLOWED_METHODS must list methods explicitly, without a wildcard.")
        return methods

    @property
    def cors_header_list(self) -> list[str]:
        headers = _comma_separated(self.cors_allowed_headers)
        if "*" in headers:
            raise CorsConfigError("CORS_ALLOWED_HEADERS must list headers explicitly, without a wildcard.")
        return headers

    @property
    def booking_service_audit_allowed(self) -> bool:
        """Only an explicit APP_ENV=development. The app_env default does not count,
        so a server where APP_ENV was never set cannot serve unauthenticated requests."""
        return "app_env" in self.model_fields_set and self.app_env.strip().lower() == "development"

    @property
    def required_db_name(self) -> str:
        """The trimmed DB_NAME. Errors give the reason only, never the value."""
        name = (self.db_name or "").strip()

        if not name:
            raise DatabaseNameConfigError(
                "DB_NAME must be set explicitly to a non-empty database name. "
                "No default database is used."
            )

        if set(name) & set(";={}"):
            raise DatabaseNameConfigError(
                "DB_NAME must not contain ';', '=', '{' or '}': the value is "
                "ambiguous in the connection string."
            )

        if name.startswith("<") and name.endswith(">"):
            raise DatabaseNameConfigError(
                "DB_NAME still holds a template placeholder. Set the approved database name."
            )

        return name

    @property
    def database_url(self) -> str:
        connection_parts = [
            f"DRIVER={{{self.db_driver}}}",
            f"SERVER={self.db_server}",
            f"DATABASE={self.required_db_name}",
        ]

        if self.db_trusted_connection:
            connection_parts.append("Trusted_Connection=yes")
        else:
            if not self.db_user or not self.db_password:
                raise ValueError(
                    "DB_USER and DB_PASSWORD are required when "
                    "DB_TRUSTED_CONNECTION=false."
                )
            connection_parts.extend(
                [
                    f"UID={self.db_user}",
                    f"PWD={self.db_password}",
                ]
            )

        connection_parts.extend(
            [
                f"Encrypt={'yes' if self.db_encrypt else 'no'}",
                (
                    "TrustServerCertificate="
                    f"{'yes' if self.db_trust_server_certificate else 'no'}"
                ),
            ]
        )

        odbc_connection_string = ";".join(connection_parts)
        return (
            "mssql+pyodbc:///?odbc_connect="
            f"{quote_plus(odbc_connection_string)}"
        )


def ensure_safe_service_auth_mode(settings: Settings) -> None:
    """Refuse to start with audit mode outside an explicit APP_ENV=development."""
    if settings.booking_service_auth_mode == "audit" and not settings.booking_service_audit_allowed:
        raise ServiceAuthModeConfigError(
            "BOOKING_SERVICE_AUTH_MODE=audit is allowed only with APP_ENV=development. "
            "Use enforce, or set APP_ENV=development on a development machine."
        )


def staging_selected(environ=None) -> bool:
    """APP_ENV=staging in the PROCESS environment (trimmed, case-insensitive).

    Decided from the real environment only, never from a .env file: in
    staging no .env is loaded anywhere in the backend (run_backend.py, the
    app lifespan, these settings), so values set by the operator cannot be
    silently replaced or filled in from Backend/.env.
    """
    env = os.environ if environ is None else environ
    return (env.get("APP_ENV") or "").strip().lower() == "staging"


@lru_cache
def get_settings() -> Settings:
    if staging_selected():
        return Settings(_env_file=None)
    return Settings()
