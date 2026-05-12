"""Entrypoint for the Montana economy Telegram bot."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.enums import ParseMode
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeDefault,
    Message,
)

from bot.config import load_settings
from bot.database import Database
from bot.handlers import build_router, remember_message_author
from bot.crypto import build_crypto_router
from bot.scheduler import BackgroundScheduler
from bot.services import EconomyService


try:  # aiogram >= 3.7
    from aiogram.client.default import DefaultBotProperties
except ImportError:  # pragma: no cover
    DefaultBotProperties = None


class ReplyAuthorCacheMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        message = event if isinstance(event, Message) else getattr(event, "message", None)
        if isinstance(message, Message):
            remember_message_author(message)
        return await handler(event, data)


async def set_bot_commands(bot: Bot) -> None:
    commands = [
        BotCommand(command="help", description="РљРѕРјР°РЅРґС‹ Р¶РёС‚РµР»СЏ С€С‚Р°С‚Р°"),
        BotCommand(command="balance", description="Р›РёС‡РЅС‹Р№ РєР°Р±РёРЅРµС‚"),
        BotCommand(command="inventory", description="Р'Р°С€ РёРЅРІРµРЅС‚Р°СЂСЊ"),
        BotCommand(command="id", description="ID РёРіСЂРѕРєР°"),
        BotCommand(command="stikid", description="ID СЃС‚РёРєРµСЂР°"),
        BotCommand(command="emojiid", description="ID premium emoji"),
        BotCommand(command="directions", description="Направления бизнеса"),
        BotCommand(command="pay", description="РџРµСЂРµРІРµСЃС‚Рё РґРµРЅСЊРіРё"),
        BotCommand(command="check", description="РЎРѕР·РґР°С‚СЊ С‡РµРє"),
        BotCommand(command="accept", description="РџРѕР»СѓС‡РёС‚СЊ С‡РµРє"),
        BotCommand(command="top", description="РўРѕРї РїРѕ USD"),
        BotCommand(command="stats", description="РЎС‚Р°С‚РёСЃС‚РёРєР° Р±РѕРіР°С‚РµР№С€РёС…"),
        BotCommand(command="treasuryusa", description="РљР°Р·РЅР° С€С‚Р°С‚Р°"),
        BotCommand(command="loan", description="Взять кредит"),
        BotCommand(command="repay", description="Погасить кредит"),
        BotCommand(command="wanteds", description="РЎРїРёСЃРѕРє СЂРѕР·С‹СЃРєР°"),
        BotCommand(command="market", description="РўРѕСЂРіРѕРІР°СЏ РїР»РѕС‰Р°РґРєР°"),
        BotCommand(command="sell", description="Р'С‹СЃС‚Р°РІРёС‚СЊ РїСЂРµРґРјРµС‚"),
        BotCommand(command="buy", description="РљСѓРїРёС‚СЊ РїСЂРµРґРјРµС‚"),
        BotCommand(command="hire", description="РС‰Сѓ СЃРѕС‚СЂСѓРґРЅРёРєР°"),
        BotCommand(command="work", description="РС‰Сѓ СЂР°Р±РѕС‚Сѓ"),
        BotCommand(command="invest", description="Р'Р»РѕР¶РёС‚СЊ РІ РѕСЂРіР°РЅРёР·Р°С†РёСЋ"),
        BotCommand(command="buisnescreate", description="РЎРѕР·РґР°С‚СЊ Р±РёР·РЅРµСЃ"),
        BotCommand(command="companycreate", description="РЎРѕР·РґР°С‚СЊ РєРѕРјРїР°РЅРёСЋ"),
        BotCommand(command="supercreate", description="РЎРѕР·РґР°С‚СЊ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёСЋ"),
        BotCommand(command="buisnespanel", description="РџР°РЅРµР»СЊ Р±РёР·РЅРµСЃР°"),
        BotCommand(command="buisnestaff", description="РЎРѕС‚СЂСѓРґРЅРёРєРё Р±РёР·РЅРµСЃР°"),
        BotCommand(command="buisnesaddstaff", description="РџСЂРёРіР»Р°СЃРёС‚СЊ РІ Р±РёР·РЅРµСЃ"),
        BotCommand(command="buisneslaries", description="Р—Р°СЂРїР»Р°С‚Р° Р±РёР·РЅРµСЃР°"),
        BotCommand(command="buisnesadd", description="РџРѕРїРѕР»РЅРёС‚СЊ Р±РёР·РЅРµСЃ"),
        BotCommand(command="buisnesdel", description="РЈРґР°Р»РёС‚СЊ Р±РёР·РЅРµСЃ"),
        BotCommand(command="buisnescreaterole", description="Р РѕР»СЊ РІ Р±РёР·РЅРµСЃРµ"),
        BotCommand(command="buisnesroleset", description="РќР°Р·РЅР°С‡РёС‚СЊ СЂРѕР»СЊ РІ Р±РёР·РЅРµСЃРµ"),
        BotCommand(command="companypanel", description="РџР°РЅРµР»СЊ РєРѕРјРїР°РЅРёРё"),
        BotCommand(command="companystaff", description="РЎРѕС‚СЂСѓРґРЅРёРєРё РєРѕРјРїР°РЅРёРё"),
        BotCommand(command="companyaddstaff", description="РџСЂРёРіР»Р°СЃРёС‚СЊ РІ РєРѕРјРїР°РЅРёСЋ"),
        BotCommand(command="companylaries", description="Р—Р°СЂРїР»Р°С‚Р° РєРѕРјРїР°РЅРёРё"),
        BotCommand(command="companyadd", description="РџРѕРїРѕР»РЅРёС‚СЊ РєРѕРјРїР°РЅРёСЋ"),
        BotCommand(command="companydel", description="РЈРґР°Р»РёС‚СЊ РєРѕРјРїР°РЅРёСЋ"),
        BotCommand(command="companycreaterole", description="Р РѕР»СЊ РІ РєРѕРјРїР°РЅРёРё"),
        BotCommand(command="companyroleset", description="РќР°Р·РЅР°С‡РёС‚СЊ СЂРѕР»СЊ РІ РєРѕРјРїР°РЅРёРё"),
        BotCommand(command="superpanel", description="РџР°РЅРµР»СЊ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёРё"),
        BotCommand(command="superstaff", description="РЎРѕС‚СЂСѓРґРЅРёРєРё СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёРё"),
        BotCommand(command="superaddstaff", description="РџСЂРёРіР»Р°СЃРёС‚СЊ РІ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёСЋ"),
        BotCommand(command="superlaries", description="Р—Р°СЂРїР»Р°С‚Р° СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёРё"),
        BotCommand(command="superadd", description="РџРѕРїРѕР»РЅРёС‚СЊ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёСЋ"),
        BotCommand(command="superdel", description="РЈРґР°Р»РёС‚СЊ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёСЋ"),
        BotCommand(command="supercreaterole", description="Р РѕР»СЊ РІ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёРё"),
        BotCommand(command="superroleset", description="РќР°Р·РЅР°С‡РёС‚СЊ СЂРѕР»СЊ РІ СЃСѓРїРµСЂ-РѕСЂРіР°РЅРёР·Р°С†РёРё"),
        BotCommand(command="buisneswithdraw", description="Вывод капитала бизнеса"),
        BotCommand(command="companywithdraw", description="Вывод капитала компании"),
        BotCommand(command="superwithdraw", description="Вывод капитала организации"),
        BotCommand(command="buisnesrolesalary", description="Зарплата роли в бизнесе"),
        BotCommand(command="companyrolesalary", description="Зарплата роли в компании"),
        BotCommand(command="superrolesalary", description="Зарплата роли в организации"),
        BotCommand(command="crypto", description="Криптовалюты - справка"),
        BotCommand(command="setoffice", description="Назначить гос-должность"),
    ]
    # Telegram показывает разные списки команд в личке и в группах (scopes).
    # Чтобы команды организаций стабильно появлялись при вводе '/',
    # публикуем один и тот же список в основных scope.
    await bot.set_my_commands(commands, scope=BotCommandScopeDefault())
    await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats())
    await bot.set_my_commands(commands, scope=BotCommandScopeAllGroupChats())


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    settings = load_settings()
    database = Database(settings)
    await database.connect()
    services = EconomyService(settings, database)
    await services.initialize_crypto_market()

    if DefaultBotProperties is not None:
        bot = Bot(
            token=settings.bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
    else:
        bot = Bot(token=settings.bot_token, parse_mode=ParseMode.HTML)

    dispatcher = Dispatcher()
    dispatcher.update.outer_middleware(ReplyAuthorCacheMiddleware())
    dispatcher.include_router(build_router(services))
    dispatcher.include_router(build_crypto_router(services))
    
    scheduler = BackgroundScheduler(services, bot)
    scheduler.start()

    await set_bot_commands(bot)

    try:
        await dispatcher.start_polling(bot)
    finally:
        await scheduler.stop()
        await bot.session.close()
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())