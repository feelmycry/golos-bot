import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonCommands

from config import TELEGRAM_TOKEN, REDIS_URL, ADMIN_IDS
from handlers import start, setup, dialog, news_analysis, briefing, admin, stocks, learning, game_app, payment, support, teacher, literature, reverse, products
from handlers.game import streak_reminder_task
from middlewares.block import BlockMiddleware
from middlewares.retry import ConnectRetryMiddleware
from middlewares.subscription import SubscriptionMiddleware
from middlewares.activity_log import ActivityLogMiddleware
from services.db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _build_storage():
    if REDIS_URL:
        try:
            from redis.asyncio import Redis
            from aiogram.fsm.storage.redis import RedisStorage
            redis = Redis.from_url(REDIS_URL, decode_responses=False)
            logging.info("FSM storage: Redis (%s)", REDIS_URL.split("@")[-1])
            return RedisStorage(redis=redis)
        except Exception as e:
            logging.warning("Redis unavailable (%s), falling back to MemoryStorage", e)
    logging.info("FSM storage: MemoryStorage (state lost on restart)")
    return MemoryStorage()


async def main():
    await init_db()

    bot = Bot(token=TELEGRAM_TOKEN)
    bot.session.middleware(ConnectRetryMiddleware())
    dp = Dispatcher(storage=_build_storage())
    dp.message.middleware(BlockMiddleware())
    dp.callback_query.middleware(BlockMiddleware())
    dp.message.middleware(SubscriptionMiddleware())
    dp.callback_query.middleware(SubscriptionMiddleware())
    dp.callback_query.middleware(ActivityLogMiddleware())
    dp.message.outer_middleware(ActivityLogMiddleware())

    dp.include_router(payment.router)
    dp.include_router(support.router)
    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(setup.router)
    dp.include_router(dialog.router)
    dp.include_router(reverse.router)
    dp.include_router(products.router)
    dp.include_router(news_analysis.router)
    dp.include_router(briefing.router)
    dp.include_router(stocks.router)
    dp.include_router(learning.router)
    dp.include_router(teacher.router)
    dp.include_router(literature.router)
    dp.include_router(game_app.router)  # игра — в мини-аппе; текстовый game.router отключён

    asyncio.create_task(streak_reminder_task(bot))

    port = int(os.getenv("PORT", 8000 if os.getenv("RAILWAY_ENVIRONMENT") else 0))
    if port:
        import uvicorn
        from api.server import app as api_app
        config = uvicorn.Config(api_app, host="0.0.0.0", port=port, log_level="warning")
        server = uvicorn.Server(config)
        asyncio.create_task(server.serve())
        logging.info("API server started on port %d", port)

    await bot.set_my_commands([
        BotCommand(command="start", description="🏠 Главное меню"),
        BotCommand(command="menu", description="≡ Меню разделов"),
        BotCommand(command="cancel", description="❌ Отменить и вернуться в меню"),
        BotCommand(command="myid", description="🔑 Мой Telegram ID"),
    ])
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())

    logging.info("Bot started. ADMIN_IDS=%s", ADMIN_IDS)
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "pre_checkout_query"])


if __name__ == "__main__":
    asyncio.run(main())
