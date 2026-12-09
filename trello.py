"""Trello'dan FAQAT O'QISH: da'vo uchun zakazning dostavka vaqti (3-modul, kodeksning 3 soat qoidasi).
Bot Trello'ga hech qachon yozmaydi (Trello botdagi qoida bilan bir xil)."""

import asyncio
import logging
import re
from datetime import datetime

import aiohttp

import logic
from config import settings

logger = logging.getLogger(__name__)
API = "https://api.trello.com/1"
_NUM = re.compile(r"(?<!\d)(\d{3,6})(?!\d)")


async def delivered_at(order: str, before: datetime) -> datetime | None:
    """Zakaz kartalari (korpus + FASAD) ichida `before` gacha oxirgi "Dastafka qilingan"ga ko'chish.
    Kalit yo'q / Trello javob bermadi / topilmadi — None (da'vo baribir qabul qilinadi)."""
    if not (settings.trello_api_key and settings.trello_token):
        return None
    auth = {"key": settings.trello_api_key, "token": settings.trello_token}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
            async with http.get(f"{API}/search", params={
                    **auth, "query": order, "idBoards": settings.trello_board_id, "modelTypes": "cards",
                    "card_fields": "name", "cards_limit": 20, "partial": "false"}) as r:
                r.raise_for_status()
                cards = (await r.json()).get("cards", [])
            # ponytail: nomidagi BIRINCHI son zakaz raqami (Trello botning order_template qoidasi);
            # ko'p karta (polniy uy) bo'lsa ham hammasining eng so'nggi dostavkasi olinadi.
            ids = [c["id"] for c in cards if (m := _NUM.search(c.get("name", ""))) and str(int(m.group(1))) == order]
            actions = []
            for card_id in ids[:6]:
                async with http.get(f"{API}/cards/{card_id}/actions", params={
                        **auth, "filter": "updateCard:idList", "fields": "date,data", "limit": 1000}) as r:
                    r.raise_for_status()
                    actions += await r.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        logger.exception("Trello: %s dostavka vaqti o'qilmadi", order)
        return None
    return logic.delivered_from_actions(actions, before)


async def list_moves(since: datetime) -> list[dict] | None:
    """Doskadagi `since` dan keyingi ro'yxat ko'chishlari (brigadir bahosi, 2026-12-09). None — o'qilmadi."""
    if not (settings.trello_api_key and settings.trello_token):
        return None
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as http:
            async with http.get(f"{API}/boards/{settings.trello_board_id}/actions", params={
                    "key": settings.trello_api_key, "token": settings.trello_token, "filter": "updateCard:idList",
                    "fields": "date,data", "since": since.isoformat(), "limit": 1000}) as r:
                r.raise_for_status()
                return await r.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        logger.exception("Trello: ro'yxat ko'chishlari o'qilmadi")
        return None
