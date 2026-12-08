# Unit tests for the notification module (app/services/notifications.py):
# who a notification is visible to, that notify() can never fail the request
# that called it, and that marking something read twice is harmless.
import asyncio

from pymongo.errors import DuplicateKeyError

from app.models import Section, User, UserRole
from app.services import notifications


def test_an_administrator_sees_every_section():
    # get_allowed_sections returns None for the system role.
    assert notifications.visible_filter(5, None) == {
        "$and": [{"$or": [{"recipient_user_id": None}, {"recipient_user_id": 5}]}]
    }


def _section_condition(query: dict) -> list[dict]:
    (_recipients, sections) = query["$and"]
    return sections["$or"]


def test_a_custom_role_sees_only_its_sections():
    query = notifications.visible_filter(5, {Section.tickets})
    assert _section_condition(query) == [
        {"section": {"$in": ["tickets"]}},
        # Plus leave notices addressed to this user alone (see below).
        {"section": {"$in": ["leave"]}, "recipient_user_id": 5},
    ]


def test_a_role_with_no_sections_sees_nothing_sectioned():
    query = notifications.visible_filter(5, set())
    assert {"section": {"$in": []}} in _section_condition(query)


def test_leave_decisions_reach_the_applicant_without_the_leave_section():
    # Anyone can apply for leave, but only approvers hold the section; the
    # "your leave was approved" notice is addressed to the applicant alone,
    # never a broadcast to everyone.
    (_open_to_all, personal) = _section_condition(notifications.visible_filter(5, {Section.orders}))
    assert personal == {"section": {"$in": ["leave"]}, "recipient_user_id": 5}


def test_a_notification_aimed_at_someone_else_is_hidden():
    # Broadcast (None) or addressed to this user. Nobody else's.
    (recipients, *_) = notifications.visible_filter(5, None)["$and"]
    assert recipients == {"$or": [{"recipient_user_id": None}, {"recipient_user_id": 5}]}


def test_reader_id_falls_back_for_the_auth_disabled_admin():
    assert notifications.reader_id(None) == notifications.LOCAL_ADMIN_USER_ID
    user = User.model_construct(id=9, mail="a@b.c", password="x", role=UserRole.admin)
    assert notifications.reader_id(user) == 9


def test_notify_never_raises(monkeypatch):
    async def _broken_counter(*_args):
        raise RuntimeError("mongo is down")

    monkeypatch.setattr(notifications, "get_next_id", _broken_counter)

    result = asyncio.run(notifications.notify("ticket.raised", "New ticket", Section.tickets))

    assert result is None


def test_marking_read_twice_is_harmless(monkeypatch):
    inserted: list[tuple[int, int]] = []

    class _StubRead:
        def __init__(self, notification_id, user_id, read_at):
            self.key = (notification_id, user_id)

        async def insert(self):
            if self.key in inserted:
                raise DuplicateKeyError("dup")
            inserted.append(self.key)

    monkeypatch.setattr(notifications, "NotificationRead", _StubRead)

    asyncio.run(notifications.mark_read(5, [1, 2]))
    asyncio.run(notifications.mark_read(5, [2, 3, 3]))

    assert sorted(inserted) == [(1, 5), (2, 5), (3, 5)]


def test_a_client_sees_only_what_is_addressed_to_them():
    # Never the team's section-wide broadcasts (recipient_user_id None).
    assert notifications.client_filter(50) == {"recipient_user_id": 50}
