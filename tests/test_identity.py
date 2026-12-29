import asyncio
import os
import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

for name in [
    "DB_PASSWORD",
    "DEEPSEEK_API_KEY",
    "EMBEDDING_API_KEY",
    "RERANKER_API_KEY",
    "APP_NAME",
]:
    os.environ.setdefault(name, "test")
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from redis.asyncio import Redis

from app.infra.database import close_database
from app.infra.security import Security, decode, token
from app.main import app
from app.modules.auth import one


class Tokens(unittest.TestCase):
    def test_invalid_tokens(self):
        cfg = Security(jwt_secret=uuid4().hex)
        for kind, ttl in [("access", -1), ("refresh", 100)]:
            with self.assertRaises(HTTPException):
                decode(cfg, token(cfg, 5, kind, "s", ttl)[0], "access")

    def test_no_trusted_header(self):
        self.assertNotIn("x-user-id", str(app.openapi()).lower())


class Agent:
    async def aget_state(self, config):
        from types import SimpleNamespace

        return SimpleNamespace(tasks=())

    checkpointer = AsyncMock()

    async def astream(self, *args, **kw):
        yield AIMessage("Test response"), {}


@unittest.skipUnless(
    os.getenv("POLICYLENS_INTEGRATION") == "1",
    "requires disposable PostgreSQL and Redis",
)
class Identity(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app.state.security = Security(chat_per_minute=1)
        app.state.redis = Redis.from_url(
            app.state.security.redis_url, decode_responses=True
        )
        app.state.agent = Agent()
        self.client = AsyncClient(
            transport=ASGITransport(app=app), base_url="http://local/api/v1/"
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await app.state.redis.aclose()
        await close_database()

    async def account(self):
        name = uuid4().hex
        data = dict(username=name, password=uuid4().hex)
        reg = await self.client.post(
            "auth/register", json=dict(data, email=name + "@example.org")
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        self.assertEqual(reg.json()["role"], "user")
        login = await self.client.post("auth/login", json=data)
        self.assertEqual(login.status_code, 200, login.text)
        return (
            {"Authorization": "Bearer " + login.json()["access_token"]},
            login.json()["refresh_token"],
            reg.json()["id"],
        )

    async def test_credentials(self):
        c = self.client
        self.assertEqual(
            (await c.get("users/me", headers={"x-user-id": "1"})).status_code, 401
        )
        d = dict(
            username=uuid4().hex,
            password=uuid4().hex,
            email=uuid4().hex + "@example.org",
        )
        self.assertEqual(
            (await c.post("auth/register", json=dict(d, role="admin"))).status_code, 422
        )
        await c.post("auth/register", json=d)
        self.assertEqual((await c.post("auth/register", json=d)).status_code, 409)
        self.assertEqual(
            (
                await c.post(
                    "auth/login",
                    json=dict(username=d["username"], password=uuid4().hex),
                )
            ).status_code,
            401,
        )

    async def test_refresh_and_logout(self):
        c = self.client
        h, r, _ = await self.account()
        results = await asyncio.gather(
            *(c.post("auth/refresh", json={"refresh_token": r}) for _ in range(2))
        )
        self.assertEqual(sorted(x.status_code for x in results), [200, 401])
        pair = next(x.json() for x in results if x.status_code == 200)
        self.assertEqual((await c.post("auth/logout", headers=h)).status_code, 204)
        self.assertEqual(
            (
                await c.get(
                    "users/me",
                    headers={"Authorization": "Bearer " + pair["access_token"]},
                )
            ).status_code,
            401,
        )
        self.assertEqual(
            (
                await c.post(
                    "auth/refresh", json={"refresh_token": pair["refresh_token"]}
                )
            ).status_code,
            401,
        )

    async def test_isolation_and_rate(self):
        c = self.client
        a, _, uid = await self.account()
        b, _, _ = await self.account()
        b["x-user-id"] = str(uid)
        key = (await c.post("chat-threads", json={}, headers=a)).json()["id"]
        path = "chat-threads/" + key
        self.assertEqual((await c.get(path + "/messages", headers=b)).status_code, 404)
        self.assertEqual((await c.delete(path, headers=b)).status_code, 404)
        self.assertEqual(
            (await c.patch(path, headers=b, json={"title": "other"})).status_code, 404
        )
        data = dict(thread_id=key, message="Hello")
        self.assertEqual((await c.post("chat", headers=b, json=data)).status_code, 404)
        self.assertIn(
            "Test response", (await c.post("chat", headers=a, json=data)).text
        )
        denied = await c.post("chat", headers=a, json=data)
        self.assertEqual(denied.status_code, 429)
        self.assertGreater(int(denied.headers["retry-after"]), 0)
        data["thread_id"] = (await c.post("chat-threads", json={}, headers=b)).json()[
            "id"
        ]
        self.assertEqual((await c.post("chat", headers=b, json=data)).status_code, 200)
        async with app.state.redis.lock("graph:" + key, timeout=10):
            self.assertEqual((await c.delete(path, headers=a)).status_code, 409)
        self.assertEqual((await c.delete(path, headers=a)).status_code, 204)

    async def test_catalogue_roles(self):
        h, _, uid = await self.account()
        c = self.client
        self.assertEqual((await c.get("products")).status_code, 200)
        self.assertTrue(await app.state.redis.keys("products:*:None"))
        self.assertEqual((await c.delete("products/cache", headers=h)).status_code, 403)
        await one("UPDATE users SET role='admin' WHERE id=:uid RETURNING id", uid=uid)
        self.assertEqual((await c.delete("products/cache", headers=h)).status_code, 204)
