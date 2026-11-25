"""Endpoints FastAPI (/api/health y webhooks de WhatsApp/Telegram) montados sobre Reflex."""

import hmac
import logging
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import Engine, text
from sqlmodel import Session

from core.ai.agent import ConversationalAgent
from core.config import settings
from core.db.database import engine as default_engine
from core.providers.channels.base import ChannelAdapter
from core.providers.channels.telegram import parse_telegram_webhook
from core.providers.channels.whatsapp import parse_whatsapp_webhook
from core.providers.menu_provider import MarkdownMenuProvider, MenuProvider
from core.services.message_router import route_incoming_message

logger = logging.getLogger(__name__)


def create_api_app(
    target_engine: Engine | None = None,
    menu_provider: MenuProvider | None = None,
    agent: ConversationalAgent | None = None,
    whatsapp_adapter: ChannelAdapter | None = None,
    telegram_adapter: ChannelAdapter | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI con healthcheck y webhooks multicanal."""
    api = FastAPI(title="Valhia Comanda API", version="0.1.0")
    active_engine = target_engine or default_engine

    def _get_menu() -> MenuProvider:
        return menu_provider or MarkdownMenuProvider(settings.MENU_FILE_PATH)

    @api.get("/api/health")
    async def healthcheck() -> JSONResponse:
        """Verifica conectividad SQLite y carga de la carta desde MenuProvider."""
        try:
            with Session(active_engine) as session:
                session.exec(text("SELECT 1"))
            items_count = len(_get_menu().get_all_items())
        except Exception as exc:
            logger.exception("Fallo en healthcheck")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "error",
                    "database": "disconnected",
                    "detail": str(exc),
                    "environment": settings.APP_ENV,
                },
            )

        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "database": "connected",
                "menu_items_loaded": items_count,
                "environment": settings.APP_ENV,
            },
        )

    @api.get("/webhook/whatsapp")
    async def verify_whatsapp_webhook(
        hub_mode: str | None = Query(default=None, alias="hub.mode"),
        hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
        hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
    ) -> PlainTextResponse:
        """Verificación inicial del webhook con Meta Cloud API."""
        expected_token = settings.WHATSAPP_VERIFY_TOKEN
        token_matches = (
            hub_verify_token is not None
            and bool(expected_token)
            and hmac.compare_digest(hub_verify_token, expected_token)
        )
        if hub_mode == "subscribe" and token_matches and hub_challenge is not None:
            return PlainTextResponse(content=hub_challenge, status_code=200)
        raise HTTPException(status_code=403, detail="Token de verificación inválido.")

    @api.post("/webhook/whatsapp")
    async def receive_whatsapp_webhook(request: Request) -> dict[str, str]:
        """Recibe mensajes de texto/botón de WhatsApp devolviendo siempre 200 OK."""
        try:
            payload: dict[str, Any] = await request.json()
        except Exception:
            logger.exception("Payload JSON inválido en /webhook/whatsapp")
            return {"status": "ok"}

        incoming = parse_whatsapp_webhook(payload)
        if incoming is None:
            return {"status": "ok"}

        try:
            with Session(active_engine) as session:
                await route_incoming_message(
                    session=session,
                    incoming=incoming,
                    agent=agent,
                    adapter=whatsapp_adapter,
                )
        except Exception:
            logger.exception("Error procesando webhook de WhatsApp para user_id=%s", incoming.user_id)

        return {"status": "ok"}

    @api.post("/webhook/telegram")
    async def receive_telegram_webhook(
        request: Request,
        x_telegram_bot_api_secret_token: str | None = Header(default=None),
    ) -> dict[str, str]:
        """Recibe updates de Telegram Bot API con validación opcional de secret token."""
        expected_secret = settings.TELEGRAM_WEBHOOK_SECRET.strip()
        if expected_secret:
            if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
                x_telegram_bot_api_secret_token, expected_secret
            ):
                raise HTTPException(status_code=403, detail="Secret token de Telegram inválido.")

        try:
            payload: dict[str, Any] = await request.json()
        except Exception:
            logger.exception("Payload JSON inválido en /webhook/telegram")
            return {"status": "ok"}

        incoming = parse_telegram_webhook(payload)
        if incoming is None:
            return {"status": "ok"}

        try:
            with Session(active_engine) as session:
                await route_incoming_message(
                    session=session,
                    incoming=incoming,
                    agent=agent,
                    adapter=telegram_adapter,
                )
        except Exception:
            logger.exception("Error procesando webhook de Telegram para user_id=%s", incoming.user_id)

        return {"status": "ok"}

    return api


api_app = create_api_app()
