import asyncio
import json
import logging
from datetime import timedelta

import requests
from pywebpush import WebPushException, webpush
from sqlalchemy import select

from core.config import settings
from core.timeutil import utcnow
from db import AsyncSessionLocal
from models.notification import Notification
from models.profile import UserProfileData
from models.users import User, UserSettings
from models.web_push import WebPushDelivery, WebPushKey, WebPushSubscription
from routers.web_push import valid_push_endpoint

logger = logging.getLogger("uvicorn.error")

MESSAGES = {
    "en": {
        "friend_request": "You have a new friend request.",
        "friend_rating": "Someone rated a title.",
        "friend_media_share": "A friend shared a title with you.",
        "friend_recommendation": "A friend recommended a title.",
        "friend_rewatch": "A friend recommended a title.",
        "watchlist_release": "A title on your watchlist was released.",
        "watchlist_streaming": "A watchlist title is available to stream.",
        "followup_alert": "You have a new release alert.",
        "rating_reminder": "You have a rating reminder.",
        "sequel_prompt": "There is a next movie to add to your watchlist.",
        "release_announcement": "Scrob has a new release announcement.",
        "default": "You have a new notification.",
    },
    "de": {
        "friend_request": "Du hast eine neue Freundschaftsanfrage.",
        "friend_rating": "Jemand hat einen Titel bewertet.",
        "friend_media_share": "Ein Freund hat einen Titel mit dir geteilt.",
        "friend_recommendation": "Ein Freund hat dir einen Titel empfohlen.",
        "friend_rewatch": "Ein Freund hat dir einen Titel empfohlen.",
        "watchlist_release": "Ein Titel auf deiner Watchlist ist erschienen.",
        "watchlist_streaming": "Ein Titel deiner Watchlist ist zum Streamen verfügbar.",
        "followup_alert": "Du hast einen neuen Veröffentlichungshinweis.",
        "rating_reminder": "Du hast eine Bewertungserinnerung.",
        "sequel_prompt": "Ein weiterer Film kann zu deiner Watchlist hinzugefügt werden.",
        "release_announcement": "Es gibt neue Versionshinweise für Scrob.",
        "default": "Du hast eine neue Benachrichtigung.",
    },
    "fr": {
        "friend_request": "Vous avez une nouvelle demande d'ami.",
        "friend_rating": "Une personne a noté un titre.",
        "friend_media_share": "Un ami a partagé un titre avec vous.",
        "friend_recommendation": "Un ami vous a recommandé un titre.",
        "friend_rewatch": "Un ami vous a recommandé un titre.",
        "watchlist_release": "Un titre de votre liste est sorti.",
        "watchlist_streaming": "Un titre de votre liste est disponible en streaming.",
        "followup_alert": "Vous avez une nouvelle alerte de sortie.",
        "rating_reminder": "Vous avez un rappel de notation.",
        "sequel_prompt": "Un film suivant peut être ajouté à votre liste.",
        "release_announcement": "Scrob a une nouvelle annonce de version.",
        "default": "Vous avez une nouvelle notification.",
    },
    "pt": {
        "friend_request": "Tens um novo pedido de amizade.",
        "friend_rating": "Alguém avaliou um título.",
        "friend_media_share": "Um amigo partilhou um título contigo.",
        "friend_recommendation": "Um amigo recomendou-te um título.",
        "friend_rewatch": "Um amigo recomendou-te um título.",
        "watchlist_release": "Um título da tua lista estreou.",
        "watchlist_streaming": "Um título da tua lista está disponível em streaming.",
        "followup_alert": "Tens um novo alerta de estreia.",
        "rating_reminder": "Tens um lembrete para avaliar.",
        "sequel_prompt": "Há um próximo filme para adicionar à tua lista.",
        "release_announcement": "Há novidades sobre a versão do Scrob.",
        "default": "Tens uma nova notificação.",
    },
}

SEQUEL_ACTIONS = {
    "en": ("Add {title} to your watchlist?", "Add to watchlist", "No thanks"),
    "de": ("{title} zur Watchlist hinzufügen?", "Zur Watchlist", "Nein danke"),
    "fr": ("Ajouter {title} à votre liste ?", "Ajouter à la liste", "Non merci"),
    "pt": ("Adicionar {title} à tua lista?", "Adicionar à lista", "Não, obrigado"),
}

FRIEND_REQUEST_ACTIONS = {
    "en": ("{actor} sent you a friend request.", "Accept", "Decline"),
    "de": ("{actor} hat dir eine Freundschaftsanfrage gesendet.", "Annehmen", "Ablehnen"),
    "fr": ("{actor} vous a envoyé une demande d'ami.", "Accepter", "Refuser"),
    "pt": ("{actor} enviou-te um pedido de amizade.", "Aceitar", "Recusar"),
}

REWATCH_ACTIONS = {
    "en": ("{actor} recommends {title}, which you have already watched.", "Add recommendation", "No thanks"),
    "de": ("{actor} empfiehlt dir {title}, den du bereits gesehen hast.", "Empfehlung hinzufügen", "Nein danke"),
    "fr": ("{actor} vous recommande {title}, que vous avez déjà vu.", "Ajouter la recommandation", "Non merci"),
    "pt": ("{actor} recomenda-te {title}, que já viste.", "Adicionar recomendação", "Não, obrigado"),
}


def push_payload(
    kind: str, language: str | None, notification_id: int, title: str | None, actor_name: str | None = None,
) -> dict[str, str | int]:
    locale = (language or "en").split("-")[0].lower()
    messages = MESSAGES.get(locale, MESSAGES["en"])
    payload: dict[str, str | int] = {"body": messages.get(kind, messages["default"])}
    if kind == "sequel_prompt" and title:
        message, add, dismiss = SEQUEL_ACTIONS.get(locale, SEQUEL_ACTIONS["en"])
        payload.update(
            body=message.format(title=title[:150]),
            type=kind,
            notification_id=notification_id,
            add_label=add,
            dismiss_label=dismiss,
        )
    elif kind == "friend_request" and actor_name:
        message, accept, decline = FRIEND_REQUEST_ACTIONS.get(locale, FRIEND_REQUEST_ACTIONS["en"])
        payload.update(
            body=message.format(actor=actor_name[:150]), type=kind, notification_id=notification_id,
            add_label=accept, dismiss_label=decline,
        )
    elif kind == "friend_rewatch" and actor_name and title:
        message, accept, decline = REWATCH_ACTIONS.get(locale, REWATCH_ACTIONS["en"])
        payload.update(
            body=message.format(actor=actor_name[:150], title=title[:150]), type=kind,
            notification_id=notification_id, add_label=accept, dismiss_label=decline,
        )
    return payload


class _NoRedirectSession(requests.Session):
    def post(self, url, **kwargs):
        kwargs["allow_redirects"] = False
        return super().post(url, **kwargs)


def _send(subscription: WebPushSubscription, private_key: str, payload: str) -> None:
    if not valid_push_endpoint(subscription.endpoint):
        raise ValueError("Unsupported push service endpoint")
    with _NoRedirectSession() as session:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=payload,
            vapid_private_key=private_key,
            vapid_claims={"sub": settings.web_push_contact},
            requests_session=session,
            timeout=10,
            ttl=86400,
        )


async def deliver_one() -> bool:
    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(
                WebPushDelivery, WebPushSubscription, Notification.type, UserSettings.ui_language,
                Notification.id, Notification.shared_media_title, User.username, UserProfileData.display_name,
            )
            .join(WebPushSubscription, WebPushSubscription.id == WebPushDelivery.subscription_id)
            .join(Notification, Notification.id == WebPushDelivery.notification_id)
            .outerjoin(UserSettings, UserSettings.user_id == WebPushSubscription.user_id)
            .outerjoin(User, User.id == Notification.actor_id)
            .outerjoin(UserProfileData, UserProfileData.user_id == User.id)
            .where(WebPushDelivery.next_attempt_at <= utcnow())
            .order_by(WebPushDelivery.next_attempt_at, WebPushDelivery.id)
            .limit(1)
            .with_for_update(of=WebPushDelivery, skip_locked=True)
        )).first()
        if not row:
            return False
        delivery, subscription, kind, language, notification_id, title, username, display_name = row
        key = await db.get(WebPushKey, 1)
        if key is None:
            raise RuntimeError("Web push key is missing")
        payload = json.dumps(push_payload(kind, language, notification_id, title, display_name or username), ensure_ascii=False)
        try:
            await asyncio.to_thread(_send, subscription, key.private_key, payload)
        except WebPushException as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in (404, 410):
                await db.delete(subscription)
                logger.info("Removed expired web push subscription %s", subscription.id)
            else:
                delivery.attempts += 1
                delivery.next_attempt_at = utcnow() + timedelta(seconds=min(3600, 30 * 2 ** min(delivery.attempts, 7)))
                logger.warning("Web push delivery %s failed (HTTP %s); retrying", delivery.id, status)
        except (requests.RequestException, ValueError) as exc:
            delivery.attempts += 1
            delivery.next_attempt_at = utcnow() + timedelta(seconds=min(3600, 30 * 2 ** min(delivery.attempts, 7)))
            logger.warning("Web push delivery %s failed (%s); retrying", delivery.id, type(exc).__name__)
        else:
            await db.delete(delivery)
        await db.commit()
        return True


async def run_web_push_worker() -> None:
    while True:
        try:
            if not await deliver_one():
                await asyncio.sleep(5)
        except Exception:
            logger.exception("Web push worker failed")
            await asyncio.sleep(30)
