import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import jobs
import redirect
import webapp
from config import settings
from db import async_session, init_db
from handlers import router
from logic import TZ
import service

# Boshqa botlarning tokeni adashib qo'yilsa — ularning menyusi va buyruqlari buziladi
# (2026-11-09 da Checklist botda shunday bo'lgan; lokal .env'da PROD Trello token turgan).
# TZ.md §11.2: Checklist botning username'ini ham shu ro'yxatga qo'shing (get_me bilan bilib oling).
FORBIDDEN_BOTS = {"melorestrellobot"}


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bot = Bot(token=settings.bot_token)
    me = await bot.get_me()
    if me.username.lower() in FORBIDDEN_BOTS:
        raise SystemExit(f"BOT_TOKEN @{me.username} — bu boshqa botning tokeni! Vazifa uchun alohida bot kerak.")
    logging.info("Vazifa bot: @%s", me.username)
    if redirect.TARGET:  # bot Trello botga ko'chgan — hech narsa ishlamaydi, faqat yo'naltiradi
        logging.info("Yo'naltirish rejimi: @%s", redirect.TARGET)
        return await redirect.run(bot, settings.port)
    jobs.BOT_USERNAME = me.username

    await init_db()
    # ponytail: FSM xotirada — deploy paytida yarim qolgan "vazifa yaratish" qadami
    # yo'qoladi (foydalanuvchi qaytadan yuboradi). Vazifaning o'zi bazada, u yo'qolmaydi.
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    await bot.set_my_commands([
        BotCommand(command="start", description="Boshlash"),
        BotCommand(command="vazifalar", description="Mening ochiq vazifalarim"),
        BotCommand(command="ball", description="Oylik vazifa jarimalari"),
        BotCommand(command="bekor", description="Joriy qadamni bekor qilish"),
    ], scope=BotCommandScopeAllPrivateChats())
    await bot.set_my_commands([BotCommand(command="ulash", description="Guruhni bo'limga ulash")],
                              scope=BotCommandScopeAllGroupChats())

    await jobs.reset_default_menu(bot)

    jobs.SCHEDULER = AsyncIOScheduler(timezone=TZ)
    jobs.schedule_all(bot)
    async with async_session() as session:
        jobs.reschedule_stats(bot, (await service.get_settings(session)).stats_times)
    jobs.SCHEDULER.start()

    await webapp.run(bot, me.username)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
