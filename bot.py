import asyncio
import logging

import sentry_sdk
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage

from config import BOT_TOKEN, REDIS_URL, SENTRY_DSN
from db.engine import init_db
from handlers import start, transaction, stats, export, settings, history, recurring, categories, help, import_csv, budget
from services.scheduler import scheduler_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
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

    bot = Bot(token=BOT_TOKEN)
    storage = RedisStorage.from_url(REDIS_URL)
    dp = Dispatcher(storage=storage)

    dp.include_routers(
        start.router,
        help.router,
        stats.router,
        export.router,
        settings.router,
        categories.router,
        budget.router,
        import_csv.router,
        history.router,
        recurring.router,
        transaction.router,  # последним — ловит все текстовые сообщения
    )

    asyncio.create_task(scheduler_loop(bot))
    logger.info("Планировщик запущен!")
    logger.info("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
