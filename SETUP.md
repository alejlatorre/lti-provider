# Setup Guide

Get the provider running and launching from **Canvas** via LTI 1.3, end to end.

LTI 1.3 is a two-sided trust setup:

1. **Canvas** registers the tool (a Developer Key) and learns the tool's URLs + public key.
2. **The provider** registers the platform (Canvas's issuer, client_id, deployment_id and endpoints) so it can verify launches and call back for grades/roster.

You'll do both. The provider is multi-tenant, so step 2 is a database row (seeded from
env for a single platform, or inserted directly for many).

---

## 1. Prerequisites

- A public **HTTPS** URL for the tool (LMSs won't talk to `http://localhost`). Use
  [ngrok](https://ngrok.com/) for local testing, or deploy somewhere with TLS.
- Canvas admin access (to create a Developer Key).
- Either **Docker**, or **Python 3.13 + [uv](https://docs.astral.sh/uv/) + PostgreSQL**.

---

## 2. Run the provider

### Option A — Docker (recommended)

```bash
cp .env.example .env          # optional; sane defaults exist
docker compose up --build
```

This starts PostgreSQL and the app, waits for the DB to be healthy, and creates the
tables automatically. The app listens on <http://localhost:8000>.

### Option B — Local

```bash
uv sync
cp .env.example .env          # set DATABASE_URL, SECRET_KEY, TOOL_URL
uv run uvicorn app.main:app --reload
```

Tables are created on startup. Sanity check either way:

```bash
curl http://localhost:8000/.well-known/jwks.json   # should return a JSON key set
```

---

## 3. Expose a public HTTPS URL

```bash
ngrok http 8000
```

Note the HTTPS forwarding URL (e.g. `https://abc123.ngrok-free.app`) — call it `TOOL_URL`.
Set it so the tool advertises the right URLs, and restart the app:

```env
TOOL_URL="https://abc123.ngrok-free.app"
```

> All endpoint URLs (`/lti/login`, `/lti/launch`, `/.well-known/jwks.json`, `/home`)
> are derived from `TOOL_URL` automatically.

---

## 4. Create a Canvas LTI Developer Key

The provider generates the exact JSON Canvas needs:

```bash
curl https://abc123.ngrok-free.app/lti/config
```

In Canvas: **Admin → Developer Keys → + Developer Key → + LTI Key**, choose
**Method: Enter URL**, and paste your config URL (`TOOL_URL/lti/config`). Or choose
**Paste JSON** and paste the output above. Key fields it sets:

| Field | Value |
| --- | --- |
| Target Link URI | `TOOL_URL/lti/launch` |
| OpenID Connect Initiation Url | `TOOL_URL/lti/login` |
| Public JWK URL | `TOOL_URL/.well-known/jwks.json` |
| Scopes | AGS line item / result / score, NRPS membership |
| Placements | `course_navigation` (resource link), `link_selection` (deep linking) |

Save and set the key to **ON**. Copy the **Client ID** (a long number shown under the key).

---

## 5. Register the platform in the provider

Tell the provider about Canvas. For a single platform, set these in `.env` and restart —
they upsert a platform + deployment on startup:

```env
LTI_ISSUER="https://canvas.instructure.com"        # Canvas's issuer (the `iss` in launches)
LTI_CLIENT_ID="<the Client ID from step 4>"
LTI_DEPLOYMENT_ID="<filled in step 6>"
LTI_AUTH_LOGIN_URL="https://sso.canvaslms.com/api/lti/authorize_redirect"
LTI_AUTH_TOKEN_URL="https://sso.canvaslms.com/login/oauth2/token"   # for AGS/NRPS
LTI_JWK_URL="https://sso.canvaslms.com/api/lti/security/jwks"
```

> **Canvas hosts.** Production Canvas cloud uses `sso.canvaslms.com`; use
> `sso.beta.canvaslms.com` / `sso.test.canvaslms.com` for beta/test, or your own domain
> for self-hosted. The **issuer** stays `https://canvas.instructure.com` for Canvas cloud.

**Multiple platforms?** Skip the env seed and insert rows directly (one `LTIPlatform`
per LMS instance, one or more `LTIDeployment` per platform). See
[`tests/create_test_deployment.py`](tests/create_test_deployment.py) for the shape.

---

## 6. Install the tool in a Canvas course

1. **Course (or Account) → Settings → Apps → + App.**
2. **Configuration Type: By Client ID**, paste the **Client ID** from step 4, Submit, Install.
3. Open the app from the course; Canvas creates a **Deployment ID** (Account/Course
   Settings → Apps → your app → gear → *Deployment Id*).
4. Put that value in `LTI_DEPLOYMENT_ID` and restart — the provider only accepts launches
   from **registered** deployments.

---

## 7. Test the launch

Click the tool in **Course Navigation**. The flow:

```
Canvas → POST TOOL_URL/lti/login   (OIDC initiation; provider mints state+nonce)
       → Canvas authenticates, POSTs a signed id_token to TOOL_URL/lti/launch
       → provider verifies signature + state + nonce + deployment, then
       → redirects to TOOL_URL/home?lti=<session token>
```

You should land on the tool page showing your name, role, and course context. The launch
is persisted (`lti_launches` table).

---

## 8. (Optional) LTI Advantage: Names & Roles, Grades

If the launch included the AGS/NRPS service claims (Canvas adds them when the tool has
the scopes) and `LTI_AUTH_TOKEN_URL` is set, the tool page links to:

- `GET /lti/names-and-roles?lti=<token>` — the course roster (NRPS)
- `GET /lti/line-items?lti=<token>` — the gradebook line items (AGS)

Both mint an OAuth2 access token via the `client_credentials` grant (a JWT assertion
signed with the tool key) and call Canvas. Publishing a score is implemented as a service
function — [`app.services.ags.submit_score`](app/services/ags.py) — ready to wire into
your own endpoint.

**Deep Linking:** launching from the `link_selection` placement sends an
`LtiDeepLinkingRequest`; the provider auto-returns a signed `LtiDeepLinkingResponse` with
a resource-link content item pointing back at the tool.

---

## 9. Going to production

- **Pin the signing key.** In dev it's auto-generated at `keys/private.pem`. In
  production set `LTI_PRIVATE_KEY` (PEM) so every instance/replica signs with the same key.
- **Use a managed PostgreSQL** and a strong `SECRET_KEY`.
- **Run over HTTPS** behind your own domain (set `TOOL_URL`).
- **Iframe embedding** is controlled by the CSP `frame-ancestors` header. It defaults to
  `LTI_ISSUER`; set `FRAME_ANCESTORS` (space-separated) to allow additional platform origins.
- The Docker image bakes a non-reload `CMD`; for production drop the `./app` volume mount
  and the `--reload` flag from `docker-compose.yml`.

---

## 10. Troubleshooting

The launch endpoints return the exact reason in the response body.

| Message | Cause | Fix |
| --- | --- | --- |
| `Missing required parameter: iss` / `login_hint` | Login wasn't a real OIDC initiation | Launch from Canvas, not by opening the URL directly |
| `Unregistered platform (iss=…, client_id=…)` | No matching `LTIPlatform` row | Register the platform (step 5); check `iss`/`client_id` match exactly |
| `Invalid or unknown state` / `State expired` | `state` missing, already used, or older than `LOGIN_STATE_TTL_SECONDS` | Re-launch; don't reuse/replay a launch; check server clock |
| `State already used` | A launch was replayed | Expected — each launch is one-time. Re-launch fresh |
| `Invalid id_token: …` | Signature/JWKS/clock failure | Verify `LTI_JWK_URL` is Canvas's JWKS; check server time skew |
| `Invalid nonce` / `Invalid azp` | `id_token` doesn't match the login | Usually a stale/replayed launch; re-launch |
| `Unsupported LTI version` / `message type` | Not a 1.3 resource-link / deep-linking launch | Confirm the placement's message type in the Developer Key |
| `Missing deployment_id` / `Unregistered deployment_id: …` | Deployment not registered | Add the Deployment ID from Canvas (step 6) |
| `This launch had no Names and Roles service` (or AGS) | Service claim absent in the launch | Add the scopes to the Developer Key and reinstall; ensure `LTI_AUTH_TOKEN_URL` is set |
| `Platform has no auth_token_url configured` | AGS/NRPS called without a token endpoint | Set `LTI_AUTH_TOKEN_URL` |
| Blank page / frame blocked in Canvas | CSP `frame-ancestors` too strict | Set `FRAME_ANCESTORS` to include the Canvas origin |

See [README.md](README.md) for the protocol overview and API reference.
