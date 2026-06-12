"""Unit tests for the LTI 1.3 provider's pure logic (no DB / no network)."""

import jwt
from fastapi.testclient import TestClient

from app.constants import (
    LTI_VERSION,
    Claim,
    MessageType,
    Role,
    normalize_role,
)
from app.models.lti import LTIPlatform
from app.services import deep_linking
from app.services.jwt_service import encode_tool_jwt
from app.services.keys import key_manager
from app.services.lti import parse_claims


# --------------------------------------------------------------------------- #
# Role normalization
# --------------------------------------------------------------------------- #
def test_normalize_role_instructor():
    roles = ["http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"]
    assert normalize_role(roles) == Role.INSTRUCTOR


def test_normalize_role_learner_default():
    assert normalize_role([]) == Role.LEARNER
    assert normalize_role(None) == Role.LEARNER


def test_normalize_role_tester_wins():
    roles = [
        "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor",
        "http://purl.imsglobal.org/vocab/lis/v2/system/person#TestUser",
    ]
    assert normalize_role(roles) == Role.TEST_LEARNER


def test_normalize_role_administrator_priority():
    roles = [
        "http://purl.imsglobal.org/vocab/lis/v2/membership#Administrator",
        "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor",
    ]
    assert normalize_role(roles) == Role.ADMINISTRATOR


def test_normalize_role_accepts_comma_string():
    assert normalize_role("a#Instructor,b#Learner") == Role.INSTRUCTOR


# --------------------------------------------------------------------------- #
# Keys / JWKS
# --------------------------------------------------------------------------- #
def test_public_jwk_shape():
    jwk = key_manager.public_jwk
    assert jwk["kty"] == "RSA"
    assert jwk["alg"] == "RS256"
    assert jwk["use"] == "sig"
    assert jwk["kid"]
    assert "=" not in jwk["n"]  # base64url, unpadded
    assert "=" not in jwk["e"]


def test_kid_is_stable():
    assert key_manager.kid == key_manager.kid
    assert key_manager.jwks == {"keys": [key_manager.public_jwk]}


# --------------------------------------------------------------------------- #
# Tool JWT signing
# --------------------------------------------------------------------------- #
def test_encode_tool_jwt_roundtrip():
    token = encode_tool_jwt({"hello": "world", "aud": "x"})
    assert jwt.get_unverified_header(token)["kid"] == key_manager.kid

    public_key = key_manager.private_key.public_key()
    decoded = jwt.decode(token, public_key, algorithms=["RS256"], audience="x")
    assert decoded["hello"] == "world"


# --------------------------------------------------------------------------- #
# Claims parsing
# --------------------------------------------------------------------------- #
def _sample_claims() -> dict:
    return {
        "iss": "https://canvas.instructure.com",
        "aud": "10000000000001",
        "sub": "user-123",
        "nonce": "abc",
        "name": "Ada Lovelace",
        "email": "ADA@example.com",
        Claim.MESSAGE_TYPE: MessageType.RESOURCE_LINK_REQUEST,
        Claim.VERSION: LTI_VERSION,
        Claim.DEPLOYMENT_ID: "1:abcdef",
        Claim.TARGET_LINK_URI: "https://tool.example.com/lti/launch",
        Claim.ROLES: ["http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"],
        Claim.CONTEXT: {"id": "course-1", "title": "Intro to CS"},
        Claim.RESOURCE_LINK: {"id": "rl-1", "title": "Week 1"},
        Claim.AGS_ENDPOINT: {
            "lineitems": "https://canvas/api/lti/courses/1/line_items",
            "scope": ["https://purl.imsglobal.org/spec/lti-ags/scope/score"],
        },
        Claim.NRPS: {
            "context_memberships_url": "https://canvas/api/lti/courses/1/names_and_roles"
        },
    }


def test_parse_claims_maps_fields():
    message = parse_claims(_sample_claims())
    assert message.issuer == "https://canvas.instructure.com"
    assert message.client_id == "10000000000001"
    assert message.deployment_id == "1:abcdef"
    assert message.message_type == MessageType.RESOURCE_LINK_REQUEST
    assert message.version == LTI_VERSION
    assert message.email == "ada@example.com"  # lowercased
    assert message.role == Role.INSTRUCTOR
    assert message.context["title"] == "Intro to CS"
    assert message.resource_link["id"] == "rl-1"
    assert message.ags_lineitems.endswith("/line_items")
    assert message.nrps_url.endswith("/names_and_roles")
    assert message.is_deep_linking is False


def test_parse_claims_audience_list():
    claims = _sample_claims()
    claims["aud"] = ["10000000000001", "other"]
    assert parse_claims(claims).client_id == "10000000000001"


def test_parse_claims_deep_linking_flag():
    claims = _sample_claims()
    claims[Claim.MESSAGE_TYPE] = MessageType.DEEP_LINKING_REQUEST
    assert parse_claims(claims).is_deep_linking is True


# --------------------------------------------------------------------------- #
# Deep Linking response
# --------------------------------------------------------------------------- #
def test_build_deep_linking_response():
    platform = LTIPlatform(
        issuer="https://canvas.instructure.com",
        client_id="10000000000001",
        auth_login_url="https://canvas/api/lti/authorize_redirect",
        jwks_url="https://canvas/api/lti/security/jwks",
    )
    token = deep_linking.build_deep_linking_response(
        platform=platform,
        deployment_id="1:abcdef",
        deep_linking_settings={
            "deep_link_return_url": "https://canvas/return",
            "data": "opaque-state",
        },
    )
    decoded = jwt.decode(
        token,
        key_manager.private_key.public_key(),
        algorithms=["RS256"],
        audience="https://canvas.instructure.com",
    )
    assert decoded[Claim.MESSAGE_TYPE] == MessageType.DEEP_LINKING_RESPONSE
    assert decoded[Claim.VERSION] == LTI_VERSION
    assert decoded[Claim.DEPLOYMENT_ID] == "1:abcdef"
    assert decoded[Claim.DL_DATA] == "opaque-state"
    assert decoded[Claim.DL_CONTENT_ITEMS][0]["type"] == "ltiResourceLink"


# --------------------------------------------------------------------------- #
# App wiring (DB-free endpoints; no lifespan, so the DB is never touched)
# --------------------------------------------------------------------------- #
def test_jwks_and_config_endpoints():
    from app.main import app

    client = TestClient(app)  # no `with` → lifespan/init_db is not run

    jwks = client.get("/.well-known/jwks.json")
    assert jwks.status_code == 200
    assert jwks.json()["keys"][0]["kid"] == key_manager.kid

    config = client.get("/lti/config")
    assert config.status_code == 200
    body = config.json()
    assert body["oidc_initiation_url"].endswith("/lti/login")
    assert body["public_jwk_url"].endswith("/.well-known/jwks.json")
    assert any(
        p["message_type"] == MessageType.DEEP_LINKING_REQUEST
        for p in body["extensions"][0]["settings"]["placements"]
    )

    # OpenAPI schema builds (validates every route's annotations).
    assert app.openapi()["info"]["title"]
