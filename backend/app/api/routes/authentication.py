# Authentication module: credential check + JWT issuance.
# login_auth returns a success message and access token on match, or 403/401
# with a reason on failure. On success, the user's last_login is updated,
# along with the IP and device it came from.
# get_my_access tells the admin sidebar which sections to show.
# impersonation_targets and impersonate let an Administrator "view as"
# another active user, with a short-lived token (core/security.py).
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status

from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import get_allowed_sections, get_authenticated_user, impersonator_id_of
from app.core.security import create_access_token, verify_password
from app.models import CustomerDetails, Role, Section, User, UserRole
from app.schemas.authentication import (
    ImpersonateRequest,
    ImpersonationTarget,
    LoginAuthRequest,
    LoginAuthResponse,
)
from app.schemas.users import MyAccessResponse

router = APIRouter(prefix="/authentication", tags=["authentication"])
logger = logging.getLogger(__name__)
_bearer_scheme = HTTPBearer(auto_error=False)

# IST has a fixed +5:30 offset (no DST), so a plain offset is enough — no
# tzdata package needed. Stripped to naive before saving so MongoDB stores
# the IST wall-clock value as-is instead of normalizing it to UTC.
IST = timezone(timedelta(hours=5, minutes=30))

# First match wins, so the browsers that build on Chrome or Safari (and say
# so in their User-Agent) are checked before them.
_BROWSERS = [
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("SamsungBrowser/", "Samsung Internet"),
    ("CriOS/", "Chrome"),
    ("FxiOS/", "Firefox"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
]
# Same idea: Android says "Linux" and iOS says "Mac OS X", so they go first.
_SYSTEMS = [
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("CrOS", "ChromeOS"),
    ("Windows", "Windows"),
    ("Macintosh", "Mac"),
    ("Linux", "Linux"),
]


def _client_ip(request: Request) -> str | None:
    # In production the backend is only reachable through nginx
    # (deploy/nginx.conf), which overwrites X-Real-IP with the real client
    # address, so it can be trusted. Local dev has no nginx and falls back to
    # the socket peer.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else None)


def _device_label(user_agent: str) -> str | None:
    if not user_agent:
        return None
    browser = next((name for marker, name in _BROWSERS if marker in user_agent), None)
    system = next((name for marker, name in _SYSTEMS if marker in user_agent), None)
    if browser and system:
        return f"{browser} on {system}"
    # Unrecognised (a script, an odd browser): keep the raw string, trimmed,
    # so there's still something to compare against.
    return browser or system or user_agent[:120]


@router.post("/login_auth", response_model=LoginAuthResponse)
async def login_auth(payload: LoginAuthRequest, request: Request) -> LoginAuthResponse:
    user = await User.find_one(User.mail == payload.email)
    if user is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid user")

    if not verify_password(payload.password, user.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="password missmatch")

    # Only reached with the right password, so saying why doesn't reveal
    # anything a wrong guess could learn.
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="account disabled")

    user.last_login = datetime.now(IST).replace(tzinfo=None)
    user.last_login_ip = _client_ip(request)
    user.last_login_device = _device_label(request.headers.get("user-agent", ""))
    await user.save()

    token = create_access_token(user_id=user.id, role=user.role.value)
    return LoginAuthResponse(message="authentication successful", access_token=token, role=user.role.value)


@router.get("/get_my_access", response_model=MyAccessResponse)
async def get_my_access(current_user: User = Depends(get_authenticated_user)) -> MyAccessResponse:
    # Read on every admin page load rather than stored at login, so a role
    # change applies the next time the user navigates instead of the next
    # time they sign in. Always authenticates for real (not get_current_user)
    # since the answer depends on who is asking.
    if current_user.role != UserRole.admin:
        return MyAccessResponse(
            user_id=current_user.id, name=current_user.name, mail=current_user.mail, role_name="Customer", sections=[]
        )

    roles = [role for role_id in current_user.role_ids if (role := await Role.get(role_id)) is not None]
    allowed = await get_allowed_sections(current_user)
    return MyAccessResponse(
        user_id=current_user.id,
        name=current_user.name,
        mail=current_user.mail,
        role_name=", ".join(role.name for role in roles),
        sections=None if allowed is None else [section for section in Section if section in allowed],
    )


async def _require_real_administrator(
    current_user: User = Depends(get_authenticated_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> User:
    # Authenticates for real even with AUTH_ENABLED off: a "view as" token has
    # to record which Administrator it came from. And never from inside
    # another impersonation, so one can't be chained into the next.
    if impersonator_id_of(credentials) is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="stop viewing as someone else first")
    if current_user.role != UserRole.admin or await get_allowed_sections(current_user) is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only an Administrator can do this")
    return current_user


async def _can_be_impersonated(user: User, administrator: User) -> bool:
    # Active accounts only, never yourself, and never another Administrator:
    # viewing as one would show nothing new, and acting as them would only
    # blur whose change was whose.
    if user.id == administrator.id or not user.is_active:
        return False
    if user.role == UserRole.admin:
        return await get_allowed_sections(user) is not None
    return True


@router.get("/impersonation_targets", response_model=list[ImpersonationTarget])
async def impersonation_targets(
    administrator: User = Depends(_require_real_administrator),
) -> list[ImpersonationTarget]:
    users = await User.find(User.is_active == True).sort(+User.id).to_list()  # noqa: E712
    clients_by_user_id = {
        client.user_id: client for client in await CustomerDetails.find(CustomerDetails.is_deleted != True).to_list()  # noqa: E712
    }

    targets: list[ImpersonationTarget] = []
    for user in users:
        if not await _can_be_impersonated(user, administrator):
            continue
        if user.role == UserRole.admin:
            targets.append(ImpersonationTarget(user_id=user.id, name=user.name or user.mail, mail=user.mail, kind="team"))
            continue
        # A client login whose client was deleted can't use the portal.
        client = clients_by_user_id.get(user.id)
        if client is None:
            continue
        targets.append(
            ImpersonationTarget(user_id=user.id, name=client.registered_name or user.mail, mail=user.mail, kind="client")
        )
    targets.sort(key=lambda target: (target.kind != "team", target.name.lower()))
    return targets


@router.post("/impersonate", response_model=LoginAuthResponse)
async def impersonate(
    payload: ImpersonateRequest,
    administrator: User = Depends(_require_real_administrator),
) -> LoginAuthResponse:
    user = await User.get(payload.user_id)
    if user is None or not await _can_be_impersonated(user, administrator):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user not found or can't be viewed as")
    if user.role == UserRole.customer:
        client = await CustomerDetails.find_one({"user_id": user.id})
        if client is None or client.is_deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user not found or can't be viewed as")

    logger.info("user %s (%s) started viewing as user %s (%s)", administrator.id, administrator.mail, user.id, user.mail)
    token = create_access_token(user_id=user.id, role=user.role.value, impersonator_id=administrator.id)
    return LoginAuthResponse(message="viewing as user", access_token=token, role=user.role.value)
