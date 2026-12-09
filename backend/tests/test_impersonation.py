# Unit tests for an Administrator's "view as" (impersonation): the token
# claim (core/security.py), its per-request check (api/deps.py) and the
# endpoints in routes/authentication.py. Users and roles are stubbed, so no
# Mongo connection is needed.
import asyncio

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api import deps
from app.api.routes import authentication
from app.core.security import create_access_token, decode_access_token
from app.models import SYSTEM_ROLE_ID, Section, UserRole

ADMIN_ID = 1
TEAM_ID = 2
CLIENT_ID = 3
OTHER_ADMIN_ID = 4


class _StubUser:
    def __init__(self, id: int, role: UserRole, role_ids: list[int], is_active: bool = True) -> None:
        self.id = id
        self.role = role
        self.role_ids = role_ids
        self.is_active = is_active
        self.mail = f"user{id}@example.com"
        self.name = f"User {id}"


class _StubRole:
    def __init__(self, sections: list[Section], is_system: bool = False) -> None:
        self.sections = sections
        self.is_system = is_system


class _StubClient:
    def __init__(self, is_deleted: bool = False) -> None:
        self.user_id = CLIENT_ID
        self.is_deleted = is_deleted
        self.registered_name = "Acme"


@pytest.fixture
def users(monkeypatch):
    users = {
        ADMIN_ID: _StubUser(ADMIN_ID, UserRole.admin, [SYSTEM_ROLE_ID]),
        TEAM_ID: _StubUser(TEAM_ID, UserRole.admin, [2]),
        CLIENT_ID: _StubUser(CLIENT_ID, UserRole.customer, []),
        OTHER_ADMIN_ID: _StubUser(OTHER_ADMIN_ID, UserRole.admin, [SYSTEM_ROLE_ID]),
    }
    roles = {SYSTEM_ROLE_ID: _StubRole([], is_system=True), 2: _StubRole([Section.orders])}

    async def get_user(user_id):
        return users.get(user_id)

    async def get_role(role_id):
        return roles.get(role_id)

    monkeypatch.setattr(deps.User, "get", get_user)
    monkeypatch.setattr(deps.Role, "get", get_role)
    monkeypatch.setattr(deps, "token_predates_restore", lambda payload: False)
    return users


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_token_records_the_administrator_and_is_short_lived():
    payload = decode_access_token(create_access_token(TEAM_ID, "admin", impersonator_id=ADMIN_ID))
    assert payload["sub"] == str(TEAM_ID)
    assert payload["imp"] == str(ADMIN_ID)
    assert payload["exp"] - payload["iat"] <= 60 * 60
    assert "imp" not in decode_access_token(create_access_token(TEAM_ID, "admin"))


def test_impersonation_token_resolves_to_the_target(users):
    token = create_access_token(TEAM_ID, "admin", impersonator_id=ADMIN_ID)
    user = asyncio.run(deps._user_from_credentials(_credentials(token)))
    assert user is users[TEAM_ID]
    assert deps.impersonator_id_of(_credentials(token)) == ADMIN_ID


@pytest.mark.parametrize("change", ["disabled", "demoted"])
def test_impersonation_ends_when_the_administrator_no_longer_is_one(users, change):
    if change == "disabled":
        users[ADMIN_ID].is_active = False
    else:
        users[ADMIN_ID].role_ids = [2]
    token = create_access_token(TEAM_ID, "admin", impersonator_id=ADMIN_ID)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(deps._user_from_credentials(_credentials(token)))
    assert caught.value.status_code == 401


def test_only_an_administrator_can_impersonate(users):
    with pytest.raises(HTTPException) as caught:
        asyncio.run(authentication._require_real_administrator(current_user=users[TEAM_ID], credentials=None))
    assert caught.value.status_code == 403


def test_cannot_impersonate_from_inside_an_impersonation(users):
    token = create_access_token(OTHER_ADMIN_ID, "admin", impersonator_id=ADMIN_ID)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(
            authentication._require_real_administrator(current_user=users[OTHER_ADMIN_ID], credentials=_credentials(token))
        )
    assert caught.value.status_code == 403


def test_who_can_be_impersonated(users):
    admin = users[ADMIN_ID]
    can = lambda user_id: asyncio.run(authentication._can_be_impersonated(users[user_id], admin))  # noqa: E731
    assert can(TEAM_ID)
    assert can(CLIENT_ID)
    assert not can(ADMIN_ID)  # yourself
    assert not can(OTHER_ADMIN_ID)  # another Administrator
    users[TEAM_ID].is_active = False
    assert not can(TEAM_ID)


@pytest.mark.parametrize("client", [None, _StubClient(is_deleted=True)])
def test_cannot_impersonate_a_client_without_a_live_client_record(users, monkeypatch, client):
    async def find_one(*_):
        return client

    monkeypatch.setattr(authentication.CustomerDetails, "find_one", find_one)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(authentication.impersonate(authentication.ImpersonateRequest(user_id=CLIENT_ID), users[ADMIN_ID]))
    assert caught.value.status_code == 404


def test_impersonate_issues_a_token_for_the_target(users):
    response = asyncio.run(authentication.impersonate(authentication.ImpersonateRequest(user_id=TEAM_ID), users[ADMIN_ID]))
    payload = decode_access_token(response.access_token)
    assert (payload["sub"], payload["imp"], response.role) == (str(TEAM_ID), str(ADMIN_ID), "admin")
