import asyncio
import logging
import socket

import aiohttp
import sentry_sdk
from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.fsm.storage.redis import RedisStorage

from config import BOT_TOKEN, REDIS_URL, SENTRY_DSN
from db.engine import init_db
from handlers import (
    admin,
    budget,
    categories,
    export,
    family,
    help,
    history,
    import_csv,
    menu,
    premium,
    recurring,
    settings,
    start,
    stats,
    templates,
    transaction,
)
from services.scheduler import scheduler_loop
from utils.rate_limit import RateLimitMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

if SENTRY_DSN:
    sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.1)
    logger.info("Sentry инициализирован")


async def main():
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не задан в .env!")
        return

    await init_db()
    logger.info("База данных инициализирована")

    connector = aiohttp.TCPConnector(family=socket.AF_INET)
    session = AiohttpSession(connector=connector)
    bot = Bot(token=BOT_TOKEN, session=session)
    storage = RedisStorage.from_url(REDIS_URL)
    dp = Dispatcher(storage=storage)

    dp.message.middleware(RateLimitMiddleware(rate=5, window=10))
    dp.callback_query.middleware(RateLimitMiddleware(rate=10, window=10))

    dp.include_routers(
        admin.router,
        start.router,
        help.router,
        premium.router,
        stats.router,
        export.router,
        settings.router,
        categories.router,
        budget.router,
        templates.router,
        family.router,
        import_csv.router,
        history.router,
        recurring.router,
        menu.router,
        transaction.router,  # последним — ловит все текстовые сообщения
    )

    asyncio.create_task(scheduler_loop(bot))
    logger.info("Планировщик запущен!")
    logger.info("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
