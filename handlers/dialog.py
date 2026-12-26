import random
from io import BytesIO

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.common import reset_state
from states.training import Training
from services.whisper import transcribe_voice
from services.claude import continue_dialog, get_feedback, get_hint, get_mid_feedback, get_session_summary
from services.db import update_messages, complete_session, get_user_stats, log_voice_message, increment_free_messages
from services.subscription import is_subscribed
from config import ADMIN_IDS

router = Router()

# Emojis shown between client phrases to add variety
_REACTION_EMOJIS = ["🤔", "💭", "🙄", "😊", "😐", "🧐", "💬", "👀", "😮", "🫤"]


def _dialog_kb():
    b = InlineKeyboardBuilder()
    b.button(text="💡 Подсказка", callback_data="dialog:hint")
    b.button(text="💬 Обратная связь", callback_data="dialog:feedback")
    b.button(text="🏁 Завершить", callback_data="dialog:end")
    b.adjust(2, 1)
    return b.as_markup()


def _after_end_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🔄 Новая тренировка", callback_data="start_training")
    b.button(text="📊 Статистика", callback_data="show_stats")
    b.adjust(1)
    return b.as_markup()


async def _send_client_reply(message: Message, client_reply: str, msg_count: int, photo_urls: list) -> None:
    """Send client reply, adding a photo on every 2nd exchange."""
    emoji = random.choice(_REACTION_EMOJIS)
    text = f"{emoji} <b>Клиент отвечает:</b>\n\n<i>«{client_reply}»</i>\n\n🎙 Ваш следующий ответ (голос или текст):"

    # Show photo every 2nd client response
    if msg_count % 2 == 0 and photo_urls:
        photo_url = photo_urls[msg_count % len(photo_urls)]
        try:
            await message.answer_photo(
                photo=photo_url,
                caption=text,
                parse_mode="HTML",
                reply_markup=_dialog_kb(),
            )
            return
        except Exception:
            pass  # Fall through to text-only

    await message.answer(text, parse_mode="HTML", reply_markup=_dialog_kb())


@router.message(Training.in_dialog, F.voice)
async def handle_voice(message: Message, state: FSMContext):
    data = await state.get_data()
    profile = data["client_profile"]
    messages: list = data["messages"]
    stage: str = data["target_stage"]
    product: str | None = data.get("product")
    session_id: int = data["session_id"]
    msg_count: int = data.get("msg_count", 0) + 1
    photo_urls: list = data.get("photo_urls", [])
    difficulty: str = data.get("difficulty", "medium")
    mode: str = data.get("mode", "full")
    hidden_product: str | None = data.get("hidden_product")
    objection_text: str | None = data.get("objection_text")

    status = await message.answer("🎧 Распознаю голос...")

    # Download voice
    bio = BytesIO()
    await message.bot.download(message.voice, destination=bio)
    bio.seek(0)

    # Transcribe
    try:
        transcription = await transcribe_voice(bio.read())
    except Exception as e:
        await status.edit_text(f"❌ Ошибка распознавания речи: {e}")
        return

    if not transcription:
        await status.edit_text(
            "❌ Не удалось распознать речь. Попробуйте говорить чётче.",
            reply_markup=_dialog_kb(),
        )
        return

    await log_voice_message(message.from_user.id, session_id, message.voice.file_id, transcription)
    messages.append({"role": "employee", "content": transcription})

    await status.edit_text("🤔 Клиент думает...")

    try:
        client_reply = await continue_dialog(profile, stage, messages, product, difficulty, mode, hidden_product, objection_text)
    except Exception as e:
        await status.edit_text(f"❌ Ошибка AI: {e}")
        return

    messages.append({"role": "client", "content": client_reply})

    await state.update_data(messages=messages, msg_count=msg_count)
    await update_messages(session_id, messages)

    await status.delete()

    # Show what employee said
    await message.answer(
        f"📝 <b>Вы сказали:</b>\n<i>{transcription}</i>",
        parse_mode="HTML",
    )

    # Show client reply (with photo every 2nd time)
    await _send_client_reply(message, client_reply, msg_count, photo_urls)

    if message.from_user.id not in ADMIN_IDS:
        if not await is_subscribed(message.from_user.id):
            used = await increment_free_messages(message.from_user.id)
            if used >= 2:
                await state.clear()
                from handlers.payment import show_paywall
                await show_paywall(message)
                return


@router.message(Training.in_dialog, F.text)
async def handle_text(message: Message, state: FSMContext):
    if message.text.startswith("/"):
        return

    data = await state.get_data()
    profile = data["client_profile"]
    messages: list = data["messages"]
    stage: str = data["target_stage"]
    product: str | None = data.get("product")
    session_id: int = data["session_id"]
    msg_count: int = data.get("msg_count", 0) + 1
    photo_urls: list = data.get("photo_urls", [])
    difficulty: str = data.get("difficulty", "medium")
    mode: str = data.get("mode", "full")
    hidden_product: str | None = data.get("hidden_product")
    objection_text: str | None = data.get("objection_text")

    user_text = message.text.strip()
    if not user_text:
        return

    messages.append({"role": "employee", "content": user_text})

    status = await message.answer("🤔 Клиент думает...")

    try:
        client_reply = await continue_dialog(profile, stage, messages, product, difficulty, mode, hidden_product, objection_text)
    except Exception as e:
        await status.edit_text(f"❌ Ошибка AI: {e}")
        return

    messages.append({"role": "client", "content": client_reply})

    await state.update_data(messages=messages, msg_count=msg_count)
    await update_messages(session_id, messages)

    await status.delete()

    await message.answer(
        f"📝 <b>Вы написали:</b>\n<i>{user_text}</i>",
        parse_mode="HTML",
    )

    await _send_client_reply(message, client_reply, msg_count, photo_urls)

    if message.from_user.id not in ADMIN_IDS:
        if not await is_subscribed(message.from_user.id):
            used = await increment_free_messages(message.from_user.id)
            if used >= 2:
                await state.clear()
                from handlers.payment import show_paywall
                await show_paywall(message)
                return


@router.callback_query(Training.in_dialog, F.data == "dialog:hint")
async def handle_hint(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    messages: list = data["messages"]
    stage: str = data["target_stage"]
    product: str | None = data.get("product")
    mode: str = data.get("mode", "full")
    hidden_product: str | None = data.get("hidden_product")

    if not messages:
        await callback.answer("Дождитесь первого ответа клиента!", show_alert=True)
        return

    await callback.answer("Анализирую...")
    hint_msg = await callback.message.answer("💡 Формирую подсказку...")

    try:
        hint = await get_hint(messages, stage, product, mode, hidden_product)
        await hint_msg.edit_text(
            f"💡 <b>Подсказка тренера:</b>\n\n{hint}",
            parse_mode="HTML",
        )
    except Exception as e:
        await hint_msg.edit_text(f"❌ Ошибка: {e}")


@router.callback_query(Training.in_dialog, F.data == "dialog:feedback")
async def handle_mid_feedback(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    messages: list = data["messages"]
    stage: str = data["target_stage"]
    product: str | None = data.get("product")
    profile: dict = data["client_profile"]
    mode: str = data.get("mode", "full")
    hidden_product: str | None = data.get("hidden_product")

    employee_turns = [m for m in messages if m["role"] == "employee"]
    if not employee_turns:
        await callback.answer("Сначала отправьте хотя бы один ответ!", show_alert=True)
        return

    await callback.answer("Анализирую...")
    fb_msg = await callback.message.answer("💬 Анализирую диалог...")

    try:
        feedback = await get_mid_feedback(messages, stage, product, profile, mode, hidden_product)
        await fb_msg.edit_text(
            f"💬 <b>Обратная связь по диалогу:</b>\n\n{feedback}",
            parse_mode="HTML",
        )
    except Exception as e:
        await fb_msg.edit_text(f"❌ Ошибка: {e}")


@router.callback_query(Training.in_dialog, F.data == "dialog:end")
async def handle_end(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    messages: list = data["messages"]
    stage: str = data["target_stage"]
    product: str | None = data.get("product")
    profile: dict = data["client_profile"]
    session_id: int = data["session_id"]
    mode: str = data.get("mode", "full")
    hidden_product: str | None = data.get("hidden_product")

    employee_turns = [m for m in messages if m["role"] == "employee"]
    if not employee_turns:
        await callback.answer("Вы ещё не сделали ни одного ответа!", show_alert=True)
        return

    await callback.answer("Завершаю...")
    summary_msg = await callback.message.answer("📊 Готовлю итоговый анализ...")

    try:
        summary = await get_session_summary(messages, stage, product, profile, mode, hidden_product)
        await complete_session(session_id, summary)

        # Adaptive difficulty suggestion
        difficulty = data.get("difficulty", "medium")
        tip = ""
        if difficulty != "hard":
            user_stats = await get_user_stats(callback.from_user.id)
            avg = user_stats.get("avg_score")
            if avg is not None and user_stats["completed"] >= 3:
                if difficulty == "easy" and avg >= 6.5:
                    tip = "\n\n💡 <i>Ваш средний балл растёт! Попробуйте <b>Средний</b> уровень сложности.</i>"
                elif difficulty == "medium" and avg >= 7.5:
                    tip = "\n\n🔥 <i>Отличный результат! Готовы к <b>Сложному</b> уровню?</i>"

        await summary_msg.edit_text(
            f"🏁 <b>Сессия завершена!</b>\n\n{summary}{tip}",
            parse_mode="HTML",
            reply_markup=_after_end_kb(),
        )
        await reset_state(state)
    except Exception as e:
        await summary_msg.edit_text(f"❌ Ошибка при формировании итогов: {e}")


@router.callback_query(F.data == "dialog:end")
async def handle_end_stale(callback: CallbackQuery, state: FSMContext):
    """Fallback: кнопка «Завершить» нажата, но state устарел (перезапуск бота)."""
    await state.clear()
    await callback.answer("Сессия устарела после перезапуска бота.", show_alert=True)
    await callback.message.answer(
        "⚠️ Сессия была прервана перезапуском бота.\n\n"
        "Нажми /start чтобы начать заново.",
    )


@router.callback_query(F.data == "dialog:hint")
async def handle_hint_stale(callback: CallbackQuery, state: FSMContext):
    """Fallback: кнопка «Подсказка» нажата после перезапуска."""
    await state.clear()
    await callback.answer("Сессия устарела после перезапуска бота.", show_alert=True)


@router.callback_query(F.data == "dialog:feedback")
async def handle_feedback_stale(callback: CallbackQuery, state: FSMContext):
    """Fallback: кнопка «Обратная связь» нажата после перезапуска."""
    await state.clear()
    await callback.answer("Сессия устарела после перезапуска бота.", show_alert=True)
