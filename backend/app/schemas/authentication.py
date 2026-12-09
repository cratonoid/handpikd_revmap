# Request/response bodies for the authentication module's login_auth endpoint.
from pydantic import BaseModel


class LoginAuthRequest(BaseModel):
    email: str
    password: str


class LoginAuthResponse(BaseModel):
    message: str
    access_token: str
    token_type: str = "bearer"
    role: str


class ImpersonationTarget(BaseModel):
    # Someone an Administrator can "view as" from the top bar.
    user_id: int
    # A team member's name, or the client's registered name.
    name: str
    mail: str
    # "team" or "client".
    kind: str


class ImpersonateRequest(BaseModel):
    user_id: int
