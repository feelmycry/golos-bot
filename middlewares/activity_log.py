from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, CallbackQuery, Message

from services.db import log_activity


class ActivityLogMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, CallbackQuery) and event.data:
            if not event.data.startswith("admin:"):
                await log_activity(event.from_user.id, "btn", event.data)
        elif isinstance(event, Message) and event.from_user:
            # Reply-keyboard presses arrive as plain text, so log text/voice too
            if event.text:
                await log_activity(event.from_user.id, "msg", event.text[:100])
            else:
                await log_activity(event.from_user.id, "msg", f"[{event.content_type}]")
        return await handler(event, data)
