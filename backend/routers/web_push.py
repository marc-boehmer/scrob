import base64
import binascii
import re
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_db
from dependencies import get_current_user
from models.users import User
from models.web_push import WebPushDelivery, WebPushKey, WebPushSubscription

router = APIRouter()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode_key(value: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid subscription key")
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid subscription key") from exc


def valid_push_endpoint(endpoint: str) -> bool:
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ""
        return (
            url.scheme == "https"
            and url.username is None
            and url.password is None
            and url.port in (None, 443)
            and not url.fragment
            and bool(url.path and url.path != "/")
            and (
                host == "fcm.googleapis.com"
                or host == "updates.push.services.mozilla.com"
                or host.endswith(".push.apple.com")
            )
        )
    except ValueError:
        return False


class EndpointRequest(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)

    @field_validator("endpoint")
    @classmethod
    def endpoint_allowed(cls, value: str) -> str:
        if not valid_push_endpoint(value):
            raise ValueError("Unsupported push service endpoint")
        return value


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=128)
    auth: str = Field(min_length=1, max_length=128)

    @field_validator("p256dh")
    @classmethod
    def valid_public_key(cls, value: str) -> str:
        try:
            raw = _decode_key(value)
            if len(raw) != 65 or raw[0] != 4:
                raise ValueError("Invalid subscription public key")
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
        except ValueError as exc:
            raise ValueError("Invalid subscription public key") from exc
        return value

    @field_validator("auth")
    @classmethod
    def valid_auth(cls, value: str) -> str:
        if len(_decode_key(value)) != 16:
            raise ValueError("Invalid subscription authentication key")
        return value


class SubscriptionRequest(EndpointRequest):
    keys: SubscriptionKeys


async def _keys(db: AsyncSession) -> WebPushKey:
    existing = await db.get(WebPushKey, 1)
    if existing:
        return existing
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    await db.execute(
        insert(WebPushKey).values(id=1, private_key=_b64(private), public_key=_b64(public))
        .on_conflict_do_nothing(index_elements=["id"])
    )
    await db.commit()
    return (await db.execute(select(WebPushKey).where(WebPushKey.id == 1))).scalar_one()


@router.get("/key")
async def public_key(_: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"public_key": (await _keys(db)).public_key}


@router.post("/status")
async def subscription_status(body: EndpointRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    subscription = (await db.execute(
        select(WebPushSubscription.id).where(
            WebPushSubscription.endpoint == body.endpoint, WebPushSubscription.user_id == user.id,
        )
    )).scalar_one_or_none()
    return {"enabled": subscription is not None}


@router.post("/subscription")
async def subscribe(body: SubscriptionRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _keys(db)
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(body.endpoint, 0))))
    old = (await db.execute(
        select(WebPushSubscription).where(WebPushSubscription.endpoint == body.endpoint).with_for_update()
    )).scalar_one_or_none()
    if old:
        if old.user_id != user.id:
            await db.execute(delete(WebPushDelivery).where(WebPushDelivery.subscription_id == old.id))
        old.user_id = user.id
        old.p256dh = body.keys.p256dh
        old.auth = body.keys.auth
    else:
        db.add(WebPushSubscription(user_id=user.id, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth))
    await db.commit()
    return {"enabled": True}


@router.post("/unsubscribe")
async def unsubscribe(body: EndpointRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(body.endpoint, 0))))
    await db.execute(delete(WebPushSubscription).where(
        WebPushSubscription.endpoint == body.endpoint, WebPushSubscription.user_id == user.id,
    ))
    await db.commit()
    return {"enabled": False}
