"""Вход в игру. Игра живёт в мини-аппе; текстовый интерфейс (handlers/game.py) отключён."""
from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import MINIAPP_URL
from services.miniapp_auth import create_token

router = Router()

_TEXT = (
    "🎮 <b>ИНВЕСТОР: ВОСХОЖДЕНИЕ</b>\n\n"
    "Игра открывается прямо в Telegram: квесты по компаниям, биржа, дуэли, гильдии и рейтинг. "
    "Весь ваш прогресс сохранён.\n\n"
    "Нажмите кнопку, чтобы начать 👇"
)


def game_button(user_id: int, text: str = "🎮 Игра") -> InlineKeyboardButton:
    if not MINIAPP_URL:
        return InlineKeyboardButton(text=text, callback_data="game:open")
    url = f"{MINIAPP_URL}?t={create_token(user_id)}"
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))


def game_kb(user_id: int):
    b = InlineKeyboardBuilder()
    b.row(game_button(user_id, "🎮 Играть"))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data="back_to_menu"))
    return b.as_markup()


async def send_game_entry(message: Message, user_id: int, prefix: str = "") -> None:
    if not MINIAPP_URL:
        await message.answer("🎮 Игра временно недоступна. Попробуйте позже.")
        return
    await message.answer(prefix + _TEXT, parse_mode="HTML", reply_markup=game_kb(user_id))


@router.callback_query(F.data.startswith("game:"))
async def open_game(callback: CallbackQuery):
    """Кнопки старой текстовой игры в прошлых сообщениях тоже ведут в мини-апп."""
    await callback.answer()
    await send_game_entry(callback.message, callback.from_user.id)
