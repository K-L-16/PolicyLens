import time
from uuid import uuid4

import jwt
from fastapi import HTTPException, Request
from pydantic import Field, SecretStr
from redis.asyncio import Redis

from app.core.config import EnvSettings


class Security(EnvSettings):
    jwt_secret: SecretStr = Field(min_length=32)
    redis_url: str = "redis://localhost:6379/0"
    chat_per_minute: int = Field(default=10, gt=0)


def cache(request: Request) -> Redis:
    return request.app.state.redis


def token(cfg, uid, kind, sid, ttl):
    now = int(time.time())
    payload = dict(
        sub=str(uid),
        kind=kind,
        sid=sid,
        jti=uuid4().hex,
        iat=now,
        exp=now + ttl,
        iss="policylens",
    )
    return jwt.encode(
        payload, cfg.jwt_secret.get_secret_value(), algorithm="HS256"
    ), payload


def invalid():
    return HTTPException(
        401, "Invalid or expired session", headers={"WWW-Authenticate": "Bearer"}
    )


def decode(cfg, encoded, kind):
    try:
        claims = jwt.decode(
            encoded,
            cfg.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            issuer="policylens",
            options={"require": ["exp", "iat", "sub", "sid", "jti", "kind"]},
        )
    except jwt.InvalidTokenError:
        raise invalid() from None
    if claims["kind"] != kind:
        raise invalid()
    return claims


ROTATE = """
if redis.call('GET',KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('SET',KEYS[1],ARGV[2],'EX',ARGV[3])
return 1
"""


async def issue(cfg, r, uid, old=None):
    sid = old["sid"] if old else uuid4().hex
    refresh, p = token(cfg, uid, "refresh", sid, 604800)
    key = "auth:refresh:" + sid
    if old:
        if not await r.eval(ROTATE, 1, key, old["jti"], p["jti"], 604800):
            raise invalid()
    else:
        await r.set(key, p["jti"], ex=604800)
    return dict(
        access_token=token(cfg, uid, "access", sid, 900)[0],
        refresh_token=refresh,
        token_type="bearer",
    )


async def revoke(r, p):
    async with r.pipeline() as pipe:
        pipe.delete("auth:refresh:" + p["sid"])
        pipe.set(
            "auth:blacklist:" + p["jti"], "1", ex=max(1, p["exp"] - int(time.time()))
        )
        await pipe.execute()


async def active(r, p):
    blocked, session = await r.mget(
        "auth:blacklist:" + p["jti"], "auth:refresh:" + p["sid"]
    )
    if blocked or not session:
        raise invalid()


WINDOW = """
local n=redis.call('INCR',KEYS[1])
if n==1 then redis.call('EXPIRE',KEYS[1],60) end
if n>tonumber(ARGV[1]) then return redis.call('TTL',KEYS[1])+1 end
return 0
"""


async def limit(r, key, maximum):
    wait = await r.eval(WINDOW, 1, "rate:" + key, maximum)
    if wait:
        raise HTTPException(
            429, "Too many requests", headers={"Retry-After": str(wait)}
        )
