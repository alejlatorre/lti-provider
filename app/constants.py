"""LTI 1.3 / LTI Advantage protocol constants.

Centralizes the IMS Global claim URIs, message types, roles and service scopes so
the rest of the codebase never hard-codes a magic string.
"""

from __future__ import annotations

LTI_VERSION = "1.3.0"


class MessageType:
    RESOURCE_LINK_REQUEST = "LtiResourceLinkRequest"
    DEEP_LINKING_REQUEST = "LtiDeepLinkingRequest"
    DEEP_LINKING_RESPONSE = "LtiDeepLinkingResponse"


# Message types we accept on the launch endpoint.
SUPPORTED_MESSAGE_TYPES = frozenset(
    {MessageType.RESOURCE_LINK_REQUEST, MessageType.DEEP_LINKING_REQUEST}
)


class Claim:
    """Fully-qualified LTI 1.3 claim URIs (the keys inside the launch `id_token`)."""

    MESSAGE_TYPE = "https://purl.imsglobal.org/spec/lti/claim/message_type"
    VERSION = "https://purl.imsglobal.org/spec/lti/claim/version"
    DEPLOYMENT_ID = "https://purl.imsglobal.org/spec/lti/claim/deployment_id"
    TARGET_LINK_URI = "https://purl.imsglobal.org/spec/lti/claim/target_link_uri"
    RESOURCE_LINK = "https://purl.imsglobal.org/spec/lti/claim/resource_link"
    CONTEXT = "https://purl.imsglobal.org/spec/lti/claim/context"
    TOOL_PLATFORM = "https://purl.imsglobal.org/spec/lti/claim/tool_platform"
    LAUNCH_PRESENTATION = (
        "https://purl.imsglobal.org/spec/lti/claim/launch_presentation"
    )
    ROLES = "https://purl.imsglobal.org/spec/lti/claim/roles"
    CUSTOM = "https://purl.imsglobal.org/spec/lti/claim/custom"

    # LTI Advantage services
    AGS_ENDPOINT = "https://purl.imsglobal.org/spec/lti-ags/claim/endpoint"
    NRPS = "https://purl.imsglobal.org/spec/lti-nrps/claim/namesroleservice"

    # Deep Linking
    DL_SETTINGS = "https://purl.imsglobal.org/spec/lti-dl/claim/deep_linking_settings"
    DL_CONTENT_ITEMS = "https://purl.imsglobal.org/spec/lti-dl/claim/content_items"
    DL_DATA = "https://purl.imsglobal.org/spec/lti-dl/claim/data"


class Scope:
    """OAuth2 scopes for LTI Advantage service calls (client_credentials grant)."""

    LINE_ITEM = "https://purl.imsglobal.org/spec/lti-ags/scope/lineitem"
    LINE_ITEM_READONLY = (
        "https://purl.imsglobal.org/spec/lti-ags/scope/lineitem.readonly"
    )
    RESULT_READONLY = "https://purl.imsglobal.org/spec/lti-ags/scope/result.readonly"
    SCORE = "https://purl.imsglobal.org/spec/lti-ags/scope/score"
    MEMBERSHIP_READONLY = (
        "https://purl.imsglobal.org/spec/lti-nrps/scope/contextmembership.readonly"
    )


# Scopes advertised in the tool configuration / requested during installation.
TOOL_SCOPES = [
    Scope.LINE_ITEM,
    Scope.RESULT_READONLY,
    Scope.SCORE,
    Scope.MEMBERSHIP_READONLY,
]


class Role:
    """Normalized course roles, in priority order."""

    TEST_LEARNER = "test_learner"
    ADMINISTRATOR = "administrator"
    INSTRUCTOR = "instructor"
    TEACHING_ASSISTANT = "teaching_assistant"
    LEARNER = "learner"


# Roles that grant teacher-level (instructor) access.
TEACHER_ROLES = frozenset(
    {Role.ADMINISTRATOR, Role.INSTRUCTOR, Role.TEACHING_ASSISTANT}
)

# Marker for the IMS test-user system role (e.g. Canvas "Student View").
TESTER_ROLE_MARKER = "TestUser"


def normalize_role(raw_roles: list[str] | str | None) -> str:
    """Collapse the raw LTI ``roles`` claim into a single normalized course role.

    The test-user role is checked first because it is a system role (outside the
    ``membership#`` course-role namespace); then context roles are preferred and
    the highest-privilege role wins.
    """
    if raw_roles is None:
        return Role.LEARNER
    if isinstance(raw_roles, str):
        base_roles = [r for r in raw_roles.split(",") if r]
    else:
        base_roles = [r for r in raw_roles if r]

    if any(TESTER_ROLE_MARKER in r for r in base_roles):
        return Role.TEST_LEARNER

    roles = [r for r in base_roles if "/membership#" in r] or base_roles
    lowered = [r.lower() for r in roles]

    if any("administrator" in r for r in lowered):
        return Role.ADMINISTRATOR
    if any(("instructor" in r or "teacher" in r) for r in lowered):
        return Role.INSTRUCTOR
    if any("teachingassistant" in r for r in lowered):
        return Role.TEACHING_ASSISTANT
    return Role.LEARNER


def is_teacher(normalized_role: str) -> bool:
    return normalized_role in TEACHER_ROLES
