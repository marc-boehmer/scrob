import base64
import importlib
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from pywebpush import WebPushException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from core.web_push import _send, deliver_one
from db import get_db
from dependencies import get_current_user
from routers.web_push import EndpointRequest, SubscriptionRequest, router, subscribe, unsubscribe, valid_push_endpoint

MIGRATION = importlib.import_module("migrations.versions.webpush_notifications")
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
ENDPOINT = "https://fcm.googleapis.com/fcm/send/test"


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _subscription(endpoint: str = ENDPOINT) -> SubscriptionRequest:
    public = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
    )
    return SubscriptionRequest(endpoint=endpoint, keys={"p256dh": _b64(public), "auth": _b64(b"a" * 16)})


class WebPushValidationTests(unittest.TestCase):
    def test_only_known_https_push_services_are_allowed(self):
        for endpoint in (ENDPOINT, "https://updates.push.services.mozilla.com/wpush/v2/x", "https://web.push.apple.com/x"):
            self.assertTrue(valid_push_endpoint(endpoint), endpoint)
        for endpoint in (
            "http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.example/x",
            "https://fcm.googleapis.com@127.0.0.1/x", "https://fcm.googleapis.com:444/x",
            "https://127.0.0.1/x", "https://fcm.googleapis.com/x#fragment",
        ):
            self.assertFalse(valid_push_endpoint(endpoint), endpoint)

    def test_subscription_keys_are_validated(self):
        self.assertEqual(_subscription().endpoint, ENDPOINT)
        for keys in ({"p256dh": "AAAA", "auth": _b64(b"a" * 16)}, {"p256dh": "!", "auth": "!"}):
            with self.assertRaises(ValidationError):
                SubscriptionRequest(endpoint=ENDPOINT, keys=keys)

    def test_sender_uses_vapid_and_disables_redirects(self):
        private_key = ec.generate_private_key(ec.SECP256R1())
        key = _b64(private_key.private_numbers().private_value.to_bytes(32, "big"))
        body = _subscription()
        subscription = SimpleNamespace(endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth)
        with patch("requests.Session.post", return_value=SimpleNamespace(status_code=201, text="", headers={})) as post:
            _send(subscription, key, '{"body":"new notification"}')
        self.assertEqual(post.call_args.args[0], ENDPOINT)
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertIn("authorization", {name.lower() for name in post.call_args.kwargs["headers"]})
        self.assertNotIn(b"new notification", post.call_args.kwargs["data"])


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL is required for PostgreSQL migration tests")
class WebPushIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine(TEST_DATABASE_URL)
        self.connection = await self.engine.connect()
        schema = "webpush_test_" + uuid.uuid4().hex
        await self.connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await self.connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
        await self.connection.execute(text("CREATE TABLE users (id integer PRIMARY KEY)"))
        await self.connection.execute(text("CREATE TABLE user_settings (user_id integer PRIMARY KEY, ui_language text)"))
        await self.connection.execute(text("""
            CREATE TABLE release_announcements (
                id serial PRIMARY KEY, version text UNIQUE, title text, body text
            )
        """))
        await self.connection.execute(text("""
            CREATE TABLE notifications (
                id serial PRIMARY KEY, user_id integer REFERENCES users(id), actor_id integer, type text,
                release_announcement_id integer, is_read boolean, created_at timestamp DEFAULT now()
            )
        """))
        await self.connection.execute(text("INSERT INTO users (id) VALUES (1), (2)"))

        def upgrade(connection):
            with Operations.context(MigrationContext.configure(connection)):
                MIGRATION.upgrade()

        await self.connection.run_sync(upgrade)
        self.session = AsyncSession(bind=self.connection, join_transaction_mode="create_savepoint")

    async def asyncTearDown(self):
        await self.session.close()
        await self.connection.rollback()
        await self.connection.close()
        await self.engine.dispose()

    async def test_migration_queues_new_notifications_and_cascades(self):
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM notifications")), 2)
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 0)
        await subscribe(_subscription(), SimpleNamespace(id=1), self.session)
        await self.connection.execute(text("INSERT INTO notifications (user_id, type) VALUES (1, 'friend_request'), (1, 'rating_reminder'), (2, 'friend_request')"))
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 2)
        await unsubscribe(EndpointRequest(endpoint=ENDPOINT), SimpleNamespace(id=1), self.session)
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 0)

    async def test_rolled_back_notifications_are_not_delivered(self):
        await subscribe(_subscription(), SimpleNamespace(id=1), self.session)
        transaction = await self.connection.begin_nested()
        await self.connection.execute(text("INSERT INTO notifications (user_id, type) VALUES (1, 'friend_request')"))
        await transaction.rollback()
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 0)

    async def test_subscription_reassigned_without_old_delivery(self):
        await subscribe(_subscription(), SimpleNamespace(id=1), self.session)
        await self.connection.execute(text("INSERT INTO notifications (user_id, type) VALUES (1, 'friend_request')"))
        await subscribe(_subscription(), SimpleNamespace(id=2), self.session)
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 0)
        await self.connection.execute(text("INSERT INTO notifications (user_id, type) VALUES (1, 'friend_rating'), (2, 'friend_request')"))
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 1)

    async def test_resurfaced_announcement_is_queued_only_once(self):
        await subscribe(_subscription(), SimpleNamespace(id=1), self.session)
        await self.connection.execute(text("""
            UPDATE notifications SET is_read = true WHERE user_id = 1 AND type = 'release_announcement'
        """))
        await self.connection.execute(text("""
            UPDATE notifications SET is_read = false, created_at = now() + interval '1 second'
            WHERE user_id = 1 AND type = 'release_announcement'
        """))
        await self.connection.execute(text("""
            UPDATE notifications SET is_read = false, created_at = now() + interval '2 seconds'
            WHERE user_id = 1 AND type = 'release_announcement'
        """))
        self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 1)

    async def test_device_subscription_http_flow(self):
        app = FastAPI()
        app.include_router(router, prefix="/web-push")
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            key = await client.get("/web-push/key")
            self.assertEqual(key.status_code, 200)
            self.assertTrue(key.json()["public_key"])
            body = _subscription().model_dump()
            status = await client.post("/web-push/status", json={"endpoint": ENDPOINT})
            self.assertFalse(status.json()["enabled"])
            response = await client.post("/web-push/subscription", json=body)
            self.assertEqual(response.status_code, 200)
            status = await client.post("/web-push/status", json={"endpoint": ENDPOINT})
            self.assertTrue(status.json()["enabled"])
            response = await client.post("/web-push/unsubscribe", json={"endpoint": ENDPOINT})
            self.assertEqual(response.status_code, 200)
            status = await client.post("/web-push/status", json={"endpoint": ENDPOINT})
            self.assertFalse(status.json()["enabled"])

    async def test_delivery_success_retry_and_expired_subscription(self):
        await subscribe(_subscription(), SimpleNamespace(id=1), self.session)
        await self.connection.execute(text("INSERT INTO notifications (user_id, type) VALUES (1, 'friend_request')"))

        def new_session():
            return AsyncSession(bind=self.connection, join_transaction_mode="create_savepoint")

        with patch("core.web_push.AsyncSessionLocal", new_session), patch("core.web_push._send") as send:
            send.side_effect = WebPushException("temporary", response=SimpleNamespace(status_code=503))
            self.assertTrue(await deliver_one())
            self.assertEqual(await self.connection.scalar(text("SELECT attempts FROM web_push_deliveries")), 1)
            await self.connection.execute(text("UPDATE web_push_deliveries SET next_attempt_at = now()"))
            send.side_effect = None
            self.assertTrue(await deliver_one())
            self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_deliveries")), 0)
            await self.connection.execute(text("INSERT INTO notifications (user_id, type) VALUES (1, 'friend_rating')"))
            send.side_effect = WebPushException("expired", response=SimpleNamespace(status_code=410))
            self.assertTrue(await deliver_one())
            self.assertEqual(await self.connection.scalar(text("SELECT count(*) FROM web_push_subscriptions")), 0)
