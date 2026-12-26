"""Режим «Я — клиент»: пользователь играет клиента, AI — эталонного сотрудника."""
import html
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from handlers.common import edit_or_answer, reset_state, send_ai_html, voice_to_text
from prompts.templates import OBJECTIONS
from services import claude
from services.db import complete_session, create_session, log_voice_message, update_messages, upsert_user
from services.product_catalog import bank_products, get_product, has_own_products
from services.subscription import can_train, use_free_message
from states.reverse import Reverse

log = logging.getLogger(__name__)
router = Router()

_busy: set[int] = set()  # пользователи, которым AI сейчас готовит ответ

_INTRO = (
    "🔄 <b>Я — клиент</b>\n\n"
    "Роли меняются: вы играете клиента, а бот — опытного сотрудника. "
    "Смотрите, как он ведёт разговор, спорьте и забирайте удачные фразы.\n\n"
)


def _products_kb(bank, segment):
    b = InlineKeyboardBuilder()
    for pid, label in bank_products(bank, segment):
        b.button(text=label, callback_data=f"rev:p:{pid}")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _dialog_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🧠 Почему так ответил", callback_data="rev:why")
    b.button(text="💬 Возразить", callback_data="rev:objections")
    b.button(text="🏁 Завершить", callback_data="rev:end")
    b.adjust(1, 2)
    return b.as_markup()


def _start_kb():
    b = InlineKeyboardBuilder()
    b.button(text="💬 Начать с возражения", callback_data="rev:objections")
    b.button(text="◀️ Другой продукт", callback_data="rev:menu")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1, 2)
    return b.as_markup()


async def _paywall(message: Message) -> None:
    from handlers.payment import show_paywall
    await show_paywall(message)


async def open_menu(message: Message, state: FSMContext, user_id: int, edit: bool) -> None:
    if not await can_train(user_id):
        await _paywall(message)
        return
    kept = await reset_state(state)
    bank, segment = kept.get("bank"), kept.get("segment")
    note = "" if has_own_products(bank, segment) else "<i>Показаны продукты Альфа-Банка.</i>\n\n"
    text = f"{_INTRO}{note}О каком продукте поговорим?"
    kb = _products_kb(bank, segment)
    if edit:
        await edit_or_answer(message, text, kb)
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "rev:menu")
async def reverse_menu(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await open_menu(callback.message, state, callback.from_user.id, edit=True)


@router.callback_query(F.data.startswith("rev:p:"))
async def reverse_start(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    user = callback.from_user
    product = callback.data.split(":")[2]
    info = get_product(product)
    if not info:
        return
    if not await can_train(user.id):
        await _paywall(callback.message)
        return
    await reset_state(state)
    await state.set_state(Reverse.in_dialog)
    await state.update_data(rev_product=product, rev_messages=[], rev_session=None)
    await upsert_user(user.id, user.username, user.first_name)
    await callback.message.answer(
        f"🔄 <b>Вы — клиент</b> · {info['label']}\n\n"
        "Вы зашли в банк, перед вами менеджер. Придумайте, кто вы и зачем пришли, "
        "и начните разговор.\n\n"
        "<i>Например: «Здравствуйте, у меня закончился вклад, думаю, что делать с деньгами».</i>\n\n"
        "🎙 Напишите или наговорите первую реплику:",
        parse_mode="HTML",
        reply_markup=_start_kb(),
    )


async def _client_says(message: Message, state: FSMContext, user_id: int, text: str) -> None:
    """Реплика клиента → ответ сотрудника."""
    if user_id in _busy:
        await message.answer("⏳ Секунду, сотрудник ещё отвечает на прошлую реплику.")
        return
    _busy.add(user_id)
    try:
        data = await state.get_data()
        product = data["rev_product"]
        messages = data["rev_messages"] + [{"role": "client", "content": text[:2000]}]
        status = await message.answer("💼 Сотрудник отвечает...")
        try:
            reply = await claude.employee_reply(messages, product)
        except Exception:
            log.exception("employee_reply failed")
            await status.edit_text("❌ Не получилось ответить. Отправьте реплику ещё раз.")
            return
        # Пока AI думал, пользователь мог уйти в меню или начать другой диалог
        now = await state.get_data()
        if (await state.get_state() != Reverse.in_dialog.state
                or now.get("rev_messages") != data["rev_messages"]
                or now.get("rev_product") != product):
            await status.delete()
            return

        messages.append({"role": "employee", "content": reply})
        session_id = data.get("rev_session")
        if session_id is None:
            session_id = await create_session(
                user_id=user_id, scenario="reverse", mode="reverse", stage="reverse",
                product=product, cohort=None, client_profile={},
            )
        await update_messages(session_id, messages)
        await state.update_data(rev_messages=messages, rev_session=session_id)
        await status.delete()
        await message.answer(
            f"💼 <b>Сотрудник:</b>\n\n<i>«{html.escape(reply)}»</i>\n\n🎙 Ваш ответ как клиента:",
            parse_mode="HTML",
            reply_markup=_dialog_kb(),
        )
        if await use_free_message(user_id):
            await reset_state(state)
            await _paywall(message)
    finally:
        _busy.discard(user_id)


@router.message(Reverse.in_dialog, F.voice)
async def reverse_voice(message: Message, state: FSMContext):
    status = await message.answer("🎧 Распознаю голос...")
    try:
        text = await voice_to_text(message)
    except Exception:
        log.exception("voice recognition failed")
        text = ""
    if not text:
        await status.edit_text("❌ Не удалось распознать речь. Попробуйте ещё раз или напишите текстом.")
        return
    data = await state.get_data()
    await log_voice_message(message.from_user.id, data.get("rev_session"), message.voice.file_id, text)
    await status.edit_text(f"📝 <b>Вы сказали:</b>\n<i>{html.escape(text[:3500])}</i>", parse_mode="HTML")
    await _client_says(message, state, message.from_user.id, text)


@router.message(Reverse.in_dialog, F.text)
async def reverse_text(message: Message, state: FSMContext):
    text = message.text.strip()
    if text and not text.startswith("/"):
        await _client_says(message, state, message.from_user.id, text)


@router.callback_query(Reverse.in_dialog, F.data == "rev:objections")
async def reverse_objections(callback: CallbackQuery):
    await callback.answer()
    b = InlineKeyboardBuilder()
    for i, (label, _) in enumerate(OBJECTIONS):
        b.button(text=label, callback_data=f"rev:o:{i}")
    b.adjust(1)
    await callback.message.answer(
        "💬 Выберите возражение и посмотрите, как его отработает сотрудник:",
        reply_markup=b.as_markup(),
    )


@router.callback_query(Reverse.in_dialog, F.data.startswith("rev:o:"))
async def reverse_objection(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    phrase = OBJECTIONS[int(callback.data.split(":")[2])][1]
    await edit_or_answer(callback.message, f"📝 <b>Вы говорите:</b>\n<i>«{phrase}»</i>")
    await _client_says(callback.message, state, callback.from_user.id, phrase)


@router.callback_query(Reverse.in_dialog, F.data == "rev:why")
async def reverse_why(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data["rev_messages"]:
        await callback.answer("Сначала начните разговор!", show_alert=True)
        return
    await callback.answer("Разбираю ответ...")
    status = await callback.message.answer("🧠 Разбираю приём...")
    try:
        text = await claude.explain_employee_reply(data["rev_messages"], data["rev_product"])
    except Exception:
        log.exception("explain_employee_reply failed")
        await status.edit_text("❌ Не получилось разобрать ответ. Попробуйте ещё раз.")
        return
    await status.delete()
    await send_ai_html(callback.message, f"🧠 <b>Почему сотрудник ответил так</b>\n\n{text}", _dialog_kb())


@router.callback_query(Reverse.in_dialog, F.data == "rev:end")
async def reverse_end(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data["rev_messages"]:
        await callback.answer("Сначала начните разговор!", show_alert=True)
        return
    await callback.answer("Завершаю...")
    product = data["rev_product"]
    status = await callback.message.answer("📋 Собираю приёмы и фразы из диалога...")
    try:
        summary = await claude.reverse_summary(data["rev_messages"], product)
    except Exception:
        log.exception("reverse_summary failed")
        await status.edit_text("❌ Не получилось подготовить разбор. Нажмите «Завершить» ещё раз.")
        return
    await complete_session(data["rev_session"], summary)
    await reset_state(state)
    await status.delete()
    b = InlineKeyboardBuilder()
    b.button(text="🎯 Теперь попробую сам", callback_data=f"prod:train:{product}")
    b.button(text="📦 Повторить продукт", callback_data=f"prod:p:{product}:0")
    b.button(text="🔄 Ещё раз клиентом", callback_data="rev:menu")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1)
    await send_ai_html(callback.message, f"🏁 <b>Разбор диалога</b>\n\n{summary}", b.as_markup())


@router.callback_query(F.data.startswith("rev:"))
async def reverse_stale(callback: CallbackQuery):
    """Кнопка из уже законченного диалога."""
    await callback.answer("Этот диалог уже завершён. Начните новый: «🔄 Я — клиент».", show_alert=True)
