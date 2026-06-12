# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Multi-tenant platform registry (`LTIPlatform` + `LTIDeployment`): platforms are
  resolved per launch by `(issuer, client_id)` instead of a single env-configured
  platform. A platform can still be seeded from `LTI_*` env vars on startup.
- Persistent tool signing key: loaded from `LTI_PRIVATE_KEY`/`LTI_PRIVATE_KEY_PATH`
  (generated once and reused) with a stable RFC 7638 `kid`, so the published JWKS
  keeps verifying signed tokens across restarts.
- Secure OIDC login: one-time-use `state`/`nonce` stored server-side with a TTL
  (`LTILoginState`) and consumed at launch (CSRF + `id_token` replay protection).
- Full launch validation: RS256 signature verified against the platform JWKS
  (kid-aware, cached), plus `iss`/`aud`/`exp`/`iat`/`nonce`/`azp`, LTI version,
  message type and registered `deployment_id` checks.
- Structured claim parsing into an `LTILaunchMessage`, normalized course roles,
  and persisted `LTILaunch` records.
- LTI Advantage services: client_credentials access-token service, Names and Role
  Provisioning (NRPS) client, Assignment and Grade Services (AGS) client
  (line items / results / score publish), and Deep Linking response signing.
- Tests: unit tests for keys/JWKS, role normalization, claim parsing, JWT signing
  and Deep Linking, plus an end-to-end login→launch integration test (success,
  replay, bad nonce, unregistered deployment).
- `Dockerfile` and `docker-compose.yml` (app + PostgreSQL with a healthcheck);
  `docker compose up --build` runs the provider with no manual database setup.
- `SETUP.md`: step-by-step Canvas setup guide (Developer Key, platform registration,
  install, launch, AGS/NRPS) with a troubleshooting table mapping the provider's error
  responses to fixes.

### Changed

- Switched JWT handling from `python-jose` to `PyJWT` (`PyJWKClient` for kid-aware,
  cached JWKS verification).
- Launch now mints a tool session token passed via URL (works inside the LMS
  iframe where third-party cookies are blocked) instead of a session cookie.
- Security headers use CSP `frame-ancestors` (configurable per platform) instead
  of the deprecated `X-Frame-Options: ALLOW-FROM`.

### Removed

- LTI 2.0 tool-proxy registration endpoints and related settings (focus on LTI 1.3).

## [0.1.0] - 2026-06-03

### Added

- FastAPI-based LTI 1.3 provider with OIDC login and JWT launch validation.
- Canvas LMS integration with developer key configuration endpoint.
- RSA key pair generation and JWKS endpoint for token verification.
- PostgreSQL-backed deployment storage via SQLModel.
- Session management with secure cookies and CORS/CSP headers.
- Apache-2.0 licensing and community documentation.
