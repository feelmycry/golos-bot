import logging
import time

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import ADMIN_IDS

log = logging.getLogger(__name__)

CHANNEL_USERNAME = "@doiteasyeasydoit"
CHANNEL_URL = "https://t.me/doiteasyeasydoit"

_SUB_TEXT = (
    "🔒 <b>Для доступа к боту нужно подписаться на канал</b>\n\n"
    "1. Нажмите кнопку «Подписаться на канал»\n"
    "2. Подпишитесь\n"
    "3. Нажмите «Я подписался ✅»"
)


def _sub_kb():
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📢 Подписаться на канал", url=CHANNEL_URL))
    kb.row(InlineKeyboardButton(text="Я подписался ✅", callback_data="check_sub"))
    return kb.as_markup()


# Сбой связи ничего не говорит о подписке: из-за него нельзя прерывать диалог
_TEMPORARY_ERRORS = (TelegramNetworkError, TelegramServerError, TelegramRetryAfter)
_RECHECK_SECONDS = 3600


class SubscriptionMiddleware(BaseMiddleware):
    def __init__(self):
        self._confirmed: dict[int, float] = {}  # user_id → когда подтвердили подписку

    async def _is_member(self, bot, user_id: int) -> bool:
        confirmed = self._confirmed.get(user_id)
        if confirmed is not None and time.monotonic() - confirmed < _RECHECK_SECONDS:
            return True
        try:
            member = await bot.get_chat_member(
                chat_id=CHANNEL_USERNAME, user_id=user_id, request_timeout=10
            )
        except _TEMPORARY_ERRORS as e:
            log.warning("Subscription check unavailable for user %s, letting in: %s", user_id, e)
            return True
        except Exception as e:
            log.warning("Subscription check failed for user %s: %s", user_id, e)
            return False  # fail closed — канал недоступен боту или ошибка настройки
        if member.status in ("left", "kicked"):
            self._confirmed.pop(user_id, None)
            return False
        self._confirmed[user_id] = time.monotonic()
        return True

    async def __call__(self, handler, event, data):
        if isinstance(event, (Message, CallbackQuery)):
            user = event.from_user
            if user and user.id not in ADMIN_IDS and not await self._is_member(data["bot"], user.id):
                if isinstance(event, Message):
                    await event.answer(_SUB_TEXT, parse_mode="HTML", reply_markup=_sub_kb())
                elif event.data == "check_sub":
                    await event.answer(
                        "❌ Вы ещё не подписались на канал. Подпишитесь и нажмите кнопку снова.",
                        show_alert=True,
                    )
                else:
                    await event.answer()
                    # Новым сообщением: правка стёрла бы реплику диалога
                    await event.message.answer(_SUB_TEXT, parse_mode="HTML", reply_markup=_sub_kb())
                return

        return await handler(event, data)
