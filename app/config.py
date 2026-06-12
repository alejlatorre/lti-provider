from functools import cached_property

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "LTI Provider"
    DEBUG_MODE: bool = False

    # Database settings
    DATABASE_URL: str

    # ------------------------------------------------------------------ #
    # Tool identity & signing keys
    #
    # The tool needs a *stable* RSA keypair so that the public JWKS it
    # publishes keeps matching the private key it signs with across restarts.
    # Provide the PEM directly via LTI_PRIVATE_KEY, or let the app load/generate
    # one at LTI_PRIVATE_KEY_PATH (generated once, then reused).
    # ------------------------------------------------------------------ #
    LTI_PRIVATE_KEY: str = ""
    LTI_PRIVATE_KEY_PATH: str = "keys/private.pem"
    LTI_KID: str = ""  # optional; derived from the key (RFC 7638 thumbprint) if empty

    # ------------------------------------------------------------------ #
    # Tool URLs (this provider). Endpoint-specific URLs are derived from
    # TOOL_URL when left blank.
    # ------------------------------------------------------------------ #
    TOOL_URL: str = "http://localhost:8000"
    TOOL_LOGIN_URL: str = ""
    TOOL_LAUNCH_URL: str = ""
    TOOL_REDIRECT_URL: str = ""
    TOOL_JWKS_URL: str = ""
    TOOL_DESCRIPTION: str = "FastAPI LTI 1.3 provider"
    TOOL_ICON_URL: str = ""

    # ------------------------------------------------------------------ #
    # Default platform seed (optional). Registers a single LMS platform from env
    # so a single-tenant `.env` keeps working. Additional platforms can be
    # registered directly in the database.
    # ------------------------------------------------------------------ #
    LTI_ISSUER: str = ""  # platform issuer (iss), e.g. https://canvas.instructure.com
    LTI_CLIENT_ID: str = ""  # client_id / aud assigned by the platform
    LTI_DEPLOYMENT_ID: str = ""  # deployment_id created on install
    LTI_AUTH_LOGIN_URL: str = ""  # platform OIDC authorization endpoint
    LTI_AUTH_TOKEN_URL: str = ""  # platform OAuth2 token endpoint (AGS / NRPS)
    LTI_JWK_URL: str = ""  # platform public JWKS endpoint
    LTI_PLATFORM_NAME: str = ""

    # OIDC login one-time-use state lifetime.
    LOGIN_STATE_TTL_SECONDS: int = 300

    # Security
    SECRET_KEY: str
    # Space-separated list of platform origins allowed to iframe this tool. When
    # empty it falls back to the seeded LTI_ISSUER (or 'self' only).
    FRAME_ANCESTORS: str = ""

    # ------------------------------------------------------------------ #
    # Derived URLs
    # ------------------------------------------------------------------ #
    @cached_property
    def login_url(self) -> str:
        return self.TOOL_LOGIN_URL or f"{self.TOOL_URL}/lti/login"

    @cached_property
    def launch_url(self) -> str:
        return self.TOOL_LAUNCH_URL or f"{self.TOOL_URL}/lti/launch"

    @cached_property
    def redirect_url(self) -> str:
        return self.TOOL_REDIRECT_URL or f"{self.TOOL_URL}/home"

    @cached_property
    def jwks_url(self) -> str:
        return self.TOOL_JWKS_URL or f"{self.TOOL_URL}/.well-known/jwks.json"

    @cached_property
    def frame_ancestors(self) -> str:
        if self.FRAME_ANCESTORS.strip():
            ancestors = self.FRAME_ANCESTORS.strip()
        elif self.LTI_ISSUER.strip():
            ancestors = self.LTI_ISSUER.strip()
        else:
            ancestors = ""
        return f"'self' {ancestors}".strip()


# Required values (DATABASE_URL, SECRET_KEY, …) are loaded from the environment;
# mypy can't see that, hence the call-arg ignore.
settings = Settings()  # type: ignore[call-arg]
