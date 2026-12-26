"""Общие помощники для хендлеров."""
import re
from io import BytesIO

from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from services.whisper import transcribe_voice


async def reset_state(state: FSMContext) -> dict:
    """Сбросить сценарий, сохранив выбранные банк и сегмент. Возвращает их."""
    data = await state.get_data()
    kept = {k: data[k] for k in ("bank", "segment") if data.get(k)}
    await state.clear()
    if kept:
        await state.update_data(**kept)
    return kept


async def edit_or_answer(message: Message, text: str, reply_markup=None) -> None:
    """Отредактировать сообщение, а если нельзя (фото, старое) — отправить новое."""
    try:
        await message.edit_text(text, parse_mode="HTML", reply_markup=reply_markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            await message.answer(text, parse_mode="HTML", reply_markup=reply_markup)


async def send_ai_html(message: Message, text: str, reply_markup=None) -> None:
    """Отправить HTML от AI: длинный — частями, с ошибкой в разметке — простым текстом."""
    chunks = []
    while len(text) > 3900:
        cut = text.rfind("\n", 0, 3900)
        cut = cut if cut > 0 else 3900
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    chunks.append(text)
    for i, chunk in enumerate(chunks):
        markup = reply_markup if i == len(chunks) - 1 else None
        try:
            await message.answer(chunk, parse_mode="HTML", reply_markup=markup)
        except TelegramBadRequest:
            await message.answer(re.sub(r"</?[a-zA-Z][^>]*>", "", chunk), reply_markup=markup)


async def voice_to_text(message: Message) -> str:
    bio = BytesIO()
    await message.bot.download(message.voice, destination=bio)
    return await transcribe_voice(bio.getvalue())
