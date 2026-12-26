"""Раздел «Продукты»: карточки, тест, вопросы AI-наставнику."""
import html
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import ADMIN_IDS
from handlers.common import edit_or_answer, reset_state, send_ai_html, voice_to_text
from services import claude
from services.db import (
    add_product_question, count_product_questions, get_passed_products, log_voice_message, save_product_quiz,
)
from services.product_catalog import (
    SCREEN_TITLES, bank_products, get_product, has_own_products, quiz, screens, updated,
)
from services.subscription import can_train
from states.products import ProductQA

log = logging.getLogger(__name__)
router = Router()

DAILY_QUESTIONS = 10
PASS_SCORE = 4
_LETTERS = "АБВ"


async def open_menu(message: Message, state: FSMContext, user_id: int, edit: bool) -> None:
    kept = await reset_state(state)
    bank, segment = kept.get("bank"), kept.get("segment")
    items = bank_products(bank, segment)
    passed = await get_passed_products(user_id)
    b = InlineKeyboardBuilder()
    for pid, label in items:
        b.button(text=f"✅ {label}" if pid in passed else label, callback_data=f"prod:p:{pid}:0")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1)
    note = "" if has_own_products(bank, segment) else "<i>Показаны продукты Альфа-Банка.</i>\n\n"
    done = sum(pid in passed for pid, _ in items)
    text = (
        "📦 <b>Продукты</b>\n\n"
        "Пять коротких экранов о каждом продукте и тест, чтобы закрепить.\n\n"
        f"{note}Изучено: <b>{done} из {len(items)}</b>\n\nВыберите продукт:"
    )
    if edit:
        await edit_or_answer(message, text, b.as_markup())
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=b.as_markup())


@router.callback_query(F.data == "prod:menu")
async def products_menu(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await open_menu(callback.message, state, callback.from_user.id, edit=True)


def card_text(pid: str, page: int) -> str:
    product = get_product(pid)
    note = f"\n\nℹ️ {product['note']}" if page == 0 else ""
    return (
        f"<b>{product['label']}</b>  ·  {page + 1}/{len(SCREEN_TITLES)}\n"
        f"<b>{SCREEN_TITLES[page]}</b>\n\n"
        f"{screens(pid)[page]}{note}\n\n"
        f"<i>Данные на {updated()}. Ставки и тарифы уточняйте в банке.</i>"
    )


def _card_kb(pid: str, page: int):
    b = InlineKeyboardBuilder()
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"prod:p:{pid}:{page - 1}"))
    if page < len(SCREEN_TITLES) - 1:
        nav.append(InlineKeyboardButton(text="Дальше ▶️", callback_data=f"prod:p:{pid}:{page + 1}"))
    b.row(*nav)
    if page == len(SCREEN_TITLES) - 1:
        b.row(InlineKeyboardButton(text="📝 Пройти тест", callback_data=f"prod:quiz:{pid}"))
        b.row(InlineKeyboardButton(text="🔄 Посмотреть, как продаёт сотрудник", callback_data=f"rev:p:{pid}"))
        b.row(InlineKeyboardButton(text="🎯 Потренироваться", callback_data=f"prod:train:{pid}"))
    b.row(InlineKeyboardButton(text="❓ Спросить по продукту", callback_data=f"prod:ask:{pid}"))
    b.row(InlineKeyboardButton(text="📦 Все продукты", callback_data="prod:menu"))
    return b.as_markup()


@router.callback_query(F.data.startswith("prod:p:"))
async def product_card(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    _, _, pid, page = callback.data.split(":")
    if not get_product(pid):
        return
    await reset_state(state)
    await edit_or_answer(callback.message, card_text(pid, int(page)), _card_kb(pid, int(page)))


# ── Тест. Номер вопроса и счёт хранятся в кнопках, поэтому он переживает рестарт бота ──

async def _show_question(message: Message, pid: str, idx: int, score: int) -> None:
    questions = quiz(pid)
    q = questions[idx]
    options = "\n".join(f"<b>{_LETTERS[i]}.</b> {o}" for i, o in enumerate(q["options"]))
    b = InlineKeyboardBuilder()
    for i in range(len(q["options"])):
        b.button(text=_LETTERS[i], callback_data=f"prod:a:{pid}:{idx}:{i}:{score}")
    b.button(text="◀️ К карточке", callback_data=f"prod:p:{pid}:0")
    b.adjust(len(q["options"]), 1)
    await edit_or_answer(
        message,
        f"📝 <b>{get_product(pid)['label']}</b>  ·  вопрос {idx + 1}/{len(questions)}\n\n"
        f"<b>{q['question']}</b>\n\n{options}",
        b.as_markup(),
    )


@router.callback_query(F.data.startswith("prod:quiz:"))
async def quiz_start(callback: CallbackQuery):
    await callback.answer()
    pid = callback.data.split(":")[2]
    if get_product(pid):
        await _show_question(callback.message, pid, 0, 0)


@router.callback_query(F.data.startswith("prod:q:"))
async def quiz_next(callback: CallbackQuery):
    await callback.answer()
    _, _, pid, idx, score = callback.data.split(":")
    await _show_question(callback.message, pid, int(idx), int(score))


@router.callback_query(F.data.startswith("prod:a:"))
async def quiz_answer(callback: CallbackQuery):
    await callback.answer()
    _, _, pid, idx, choice, score = callback.data.split(":")
    idx, choice, score = int(idx), int(choice), int(score)
    questions = quiz(pid)
    q = questions[idx]
    right = choice == q["correct"]
    score += right
    b = InlineKeyboardBuilder()
    if idx + 1 < len(questions):
        b.button(text="Дальше ▶️", callback_data=f"prod:q:{pid}:{idx + 1}:{score}")
    else:
        b.button(text="🏁 Результат", callback_data=f"prod:r:{pid}:{score}")
    verdict = "✅ <b>Верно!</b>" if right else (
        f"❌ <b>Не совсем.</b>\nВаш ответ: {q['options'][choice]}")
    await edit_or_answer(
        callback.message,
        f"<b>{q['question']}</b>\n\n{verdict}\nПравильный ответ: <b>{q['options'][q['correct']]}</b>\n\n💡 {q['why']}",
        b.as_markup(),
    )


@router.callback_query(F.data.startswith("prod:r:"))
async def quiz_result(callback: CallbackQuery):
    await callback.answer()
    _, _, pid, score = callback.data.split(":")
    score = int(score)
    passed = score >= PASS_SCORE
    await save_product_quiz(callback.from_user.id, pid, score, passed)
    b = InlineKeyboardBuilder()
    if passed:
        b.button(text="🎯 Потренироваться на клиенте", callback_data=f"prod:train:{pid}")
        b.button(text="🔄 Посмотреть, как продаёт сотрудник", callback_data=f"rev:p:{pid}")
    else:
        b.button(text="🔁 Пройти ещё раз", callback_data=f"prod:quiz:{pid}")
        b.button(text="📖 Перечитать карточку", callback_data=f"prod:p:{pid}:0")
    b.button(text="📦 Все продукты", callback_data="prod:menu")
    b.adjust(1)
    tail = (
        "Продукт отмечен как изученный ✅\nТеперь закрепите его в разговоре."
        if passed else f"Для отметки нужно {PASS_SCORE} верных ответа. Перечитайте карточку и попробуйте снова."
    )
    await edit_or_answer(
        callback.message,
        f"🏁 <b>{get_product(pid)['label']}</b>\n\nВерных ответов: <b>{score} из {len(quiz(pid))}</b>\n\n{tail}",
        b.as_markup(),
    )


# ── Переход в тренировку с уже выбранным продуктом ──

@router.callback_query(F.data.startswith("prod:train:"))
async def train_product(callback: CallbackQuery, state: FSMContext):
    from handlers.setup import _cohort_kb
    from states.training import Training
    await callback.answer()
    pid = callback.data.split(":")[2]
    if not get_product(pid):
        return
    if not await can_train(callback.from_user.id):
        from handlers.payment import show_paywall
        await show_paywall(callback.message)
        return
    await reset_state(state)
    await state.update_data(scenario="deposit", mode="full", target_stage="full", product=pid)
    await state.set_state(Training.choosing_cohort)
    await callback.message.answer(
        f"🎯 <b>Тренировка</b> · {get_product(pid)['label']}\n\n"
        "Теперь вы сотрудник. Выберите когортную группу клиента:",
        parse_mode="HTML",
        reply_markup=_cohort_kb(),
    )


# ── Вопросы по продукту ──

def _ask_kb(pid: str):
    b = InlineKeyboardBuilder()
    b.button(text="◀️ К карточке", callback_data=f"prod:p:{pid}:0")
    b.button(text="📦 Все продукты", callback_data="prod:menu")
    b.adjust(2)
    return b.as_markup()


@router.callback_query(F.data.startswith("prod:ask:"))
async def ask_start(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    pid = callback.data.split(":")[2]
    if not get_product(pid):
        return
    await reset_state(state)
    await state.set_state(ProductQA.asking)
    await state.update_data(qa_product=pid, qa_history=[])
    await callback.message.answer(
        f"❓ <b>{get_product(pid)['label']}</b>\n\n"
        "Напишите или наговорите вопрос — отвечу простыми словами.\n"
        "<i>Например: «Чем это лучше вклада?»</i>",
        parse_mode="HTML",
        reply_markup=_ask_kb(pid),
    )


async def _answer_question(message: Message, state: FSMContext, question: str) -> None:
    user_id = message.from_user.id
    data = await state.get_data()
    pid = data["qa_product"]
    limited = user_id not in ADMIN_IDS
    if limited and await count_product_questions(user_id) >= DAILY_QUESTIONS:
        await message.answer(
            f"На сегодня лимит вопросов исчерпан ({DAILY_QUESTIONS} в день). "
            "Завтра можно продолжить, а карточки и тесты доступны без ограничений.",
            reply_markup=_ask_kb(pid),
        )
        return
    if limited:
        await add_product_question(user_id)
    history = data["qa_history"] + [{"role": "user", "content": question[:2000]}]
    status = await message.answer("💭 Думаю...")
    try:
        answer = await claude.product_answer(history, pid)
    except Exception:
        log.exception("product_answer failed")
        await status.edit_text("❌ Не получилось ответить. Попробуйте ещё раз.")
        return
    history.append({"role": "assistant", "content": answer})
    if await state.get_state() == ProductQA.asking.state and (await state.get_data()).get("qa_product") == pid:
        await state.update_data(qa_history=history[-10:])
    await status.delete()
    await send_ai_html(message, answer, _ask_kb(pid))


@router.message(ProductQA.asking, F.voice)
async def ask_voice(message: Message, state: FSMContext):
    try:
        text = await voice_to_text(message)
    except Exception:
        log.exception("voice recognition failed")
        text = ""
    if not text:
        await message.answer("❌ Не удалось распознать речь. Попробуйте ещё раз или напишите текстом.")
        return
    await log_voice_message(message.from_user.id, None, message.voice.file_id, text)
    await message.answer(f"📝 <i>{html.escape(text[:3500])}</i>", parse_mode="HTML")
    await _answer_question(message, state, text)


@router.message(ProductQA.asking, F.text)
async def ask_text(message: Message, state: FSMContext):
    text = message.text.strip()
    if text and not text.startswith("/"):
        await _answer_question(message, state, text)
