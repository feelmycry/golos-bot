import asyncio
import logging

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramNetworkError
from aiohttp import ClientConnectorError

log = logging.getLogger(__name__)


class ConnectRetryMiddleware(BaseRequestMiddleware):
    """Повторяет запрос к Telegram, если не удалось даже соединиться.

    Другие сетевые ошибки не повторяем: запрос мог дойти, и сообщение задвоится.
    """

    def __init__(self, delays=(0.5, 1.5)):
        self.delays = delays

    async def __call__(self, make_request, bot, method):
        for delay in self.delays:
            try:
                return await make_request(bot, method)
            except TelegramNetworkError as e:
                if not isinstance(e.__cause__ or e.__context__, ClientConnectorError):
                    raise
                log.warning("Telegram connect failed on %s, retrying", type(method).__name__)
                await asyncio.sleep(delay)
        return await make_request(bot, method)
