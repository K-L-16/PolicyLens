import asyncio
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.infra.database import AsyncSessionFactory
from app.infra.security import active, cache, decode, invalid, issue, limit, revoke

router = APIRouter(prefix="/api/v1", tags=["Identity"])
hashing = PasswordHash.recommended()
dummy = hashing.hash(uuid4().hex)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,64}$")
    password: str = Field(min_length=10, max_length=128)


class Registration(Login):
    email: str = Field(max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Refresh(BaseModel):
    refresh_token: str = Field(max_length=2048)


async def one(query, **params):
    async with AsyncSessionFactory.begin() as db:
        row = (await db.execute(text(query), params)).mappings().first()
        return dict(row) if row else None


async def user(uid):
    u = await one(
        "SELECT id,username,email,role FROM users WHERE id=:uid AND status='active'",
        uid=int(uid),
    )
    if not u:
        raise invalid()
    return u


async def principal(
    request: Request, auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())
):
    p = decode(request.app.state.security, auth.credentials, "access")
    await active(cache(request), p)
    request.state.claims = p
    return await user(p["sub"])


async def current_id(u=Depends(principal)) -> int:
    return u["id"]


async def admin(u=Depends(principal)):
    if u["role"] != "admin":
        raise HTTPException(403, "Admin role required")
    return u


async def throttle(request: Request):
    await limit(cache(request), "auth:" + request.client.host, 20)


@router.post("/auth/register", status_code=201, dependencies=[Depends(throttle)])
async def register(data: Registration):
    digest = await asyncio.to_thread(hashing.hash, data.password)
    try:
        return await one(
            "INSERT INTO users(username,email,password_hash) VALUES (:name,:email,:digest) RETURNING id,username,email,role",
            name=data.username.lower(),
            email=data.email.lower(),
            digest=digest,
        )
    except IntegrityError:
        raise HTTPException(409, "Username or email unavailable") from None


@router.post("/auth/login", dependencies=[Depends(throttle)])
async def login(data: Login, request: Request):
    u = await one(
        "SELECT id,password_hash FROM users WHERE username=:name AND status='active'",
        name=data.username.lower(),
    )
    ok = await asyncio.to_thread(
        hashing.verify, data.password, u["password_hash"] if u else dummy
    )
    if not ok or not u:
        raise HTTPException(401, "Invalid credentials")
    return await issue(request.app.state.security, cache(request), u["id"])


@router.post("/auth/refresh")
async def refresh(data: Refresh, request: Request):
    cfg = request.app.state.security
    p = decode(cfg, data.refresh_token, "refresh")
    u = await user(p["sub"])
    return await issue(cfg, cache(request), u["id"], p)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, u=Depends(principal)):
    await revoke(cache(request), request.state.claims)


@router.get("/users/me")
async def me(u=Depends(principal)):
    return u
