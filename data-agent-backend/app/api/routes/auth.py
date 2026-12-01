"""Authentication API routes."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.auth.sso_client import authenticate_user, create_access_token

router = APIRouter(prefix="/auth", tags=["Auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str
    roles: list[str]


@router.post("/login", response_model=LoginResponse)
async def login(req: LoginRequest):
    """Username/password login (fallback when SSO is disabled)."""
    user_info = authenticate_user(req.username, req.password)
    if not user_info:
        raise HTTPException(status_code=401, detail="认证失败")

    token = create_access_token(data={
        "sub": user_info["user_id"],
        "username": user_info["username"],
        "roles": user_info["roles"],
    })

    return LoginResponse(
        access_token=token,
        user_id=user_info["user_id"],
        username=user_info["username"],
        roles=user_info["roles"],
    )
