import random

from aiogram import Router, F
from aiogram.types import CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from states.training import Training
from services.client_gen import generate_client
from services.claude import get_opening_message
from services.db import upsert_user, create_session, update_messages, get_user_stats, get_free_messages_used
from services.photos import fetch_photos
from services.subscription import is_subscribed
from config import ADMIN_IDS
from prompts.templates import build_prior_stages_context, STAGE_NAMES, PRODUCT_INFO, OBJECTIONS

router = Router()

_MOOD_EMOJI = {
    "спокоен": "😐", "спокойна": "😐",
    "немного нервничает": "😰",
    "доброжелателен": "🙂", "доброжелательна": "🙂",
    "задумчив": "🤔", "задумчива": "🤔",
    "немного торопится": "⏱",
    "расположен к общению": "😊", "расположена к общению": "😊",
    "устал после работы": "😓", "устала после работы": "😓",
    "любопытен": "👀", "любопытна": "👀",
}


# ── Keyboards ────────────────────────────────────────────────────────────────

def _scenario_kb():
    b = InlineKeyboardBuilder()
    b.button(text="💰 Оформление депозита", callback_data="scenario:deposit")
    b.button(text="🏦 Другая операция", callback_data="scenario:other")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _mode_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🎯 Полная встреча", callback_data="mode:full")
    b.button(text="📍 Конкретный этап", callback_data="mode:stage")
    b.button(text="🔍 Подобрать продукт клиенту", callback_data="mode:identify")
    b.button(text="◀️ Назад", callback_data="setup:back:scenario")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1, 1, 1, 2)
    return b.as_markup()


def _objection_kb():
    b = InlineKeyboardBuilder()
    for i, (label, _) in enumerate(OBJECTIONS):
        b.button(text=label, callback_data=f"objection:{i}")
    b.button(text="◀️ Назад", callback_data="setup:back:difficulty")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _difficulty_kb():
    b = InlineKeyboardBuilder()
    b.button(text="😊 Лёгкий — клиент открыт и позитивен", callback_data="difficulty:easy")
    b.button(text="😐 Средний — реалистичный клиент", callback_data="difficulty:medium")
    b.button(text="😤 Сложный — скептик, закрытый, с возражениями", callback_data="difficulty:hard")
    b.button(text="◀️ Назад", callback_data="setup:back:cohort")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1, 1, 1, 2)
    return b.as_markup()


def _stage_kb():
    b = InlineKeyboardBuilder()
    b.button(text="👋 Приветствие", callback_data="stage:greeting")
    b.button(text="🔍 Выявление потребности", callback_data="stage:needs")
    b.button(text="📢 Презентация продукта", callback_data="stage:presentation")
    b.button(text="💬 Отработка возражений", callback_data="stage:objections")
    b.button(text="🤝 Закрытие сделки", callback_data="stage:closing")
    b.button(text="◀️ Назад", callback_data="setup:back:mode")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1, 1, 1, 1, 1, 2)
    return b.as_markup()


def _product_kb(bank: str | None = None, segment: str | None = None, back_cb: str = "setup:back:mode"):
    b = InlineKeyboardBuilder()
    if bank == "vtb" and segment == "premium":
        b.button(text="📦 Пакет услуг Привилегия", callback_data="product:vtbpp_pkg")
        b.button(text="📈 ОПИФ и ДУ (РДУ)", callback_data="product:vtbpp_opifdu")
        b.button(text="🛡 ИСЖ Согаз", callback_data="product:vtbpp_isj_sg")
        b.button(text="🛡 ИСЖ Росгосстрах", callback_data="product:vtbpp_isj_rg")
        b.button(text="🏦 ПДС", callback_data="product:vtbpp_pds")
        b.button(text="📊 СОВ", callback_data="product:vtbpp_sov")
        b.button(text="💧 Фонд ликвидности", callback_data="product:vtbpp_liq")
        b.button(text="🥇 Монеты и слитки", callback_data="product:vtbpp_metals")
    elif bank == "vtb" and segment == "mass":
        b.button(text="📈 Продукты УК", callback_data="product:vtbpm_uk")
        b.button(text="🛡 ИСЖ", callback_data="product:vtbpm_isj")
        b.button(text="🛡 НСЖ", callback_data="product:vtbpm_nsj")
        b.button(text="🏦 ПДС", callback_data="product:vtbpm_pds")
        b.button(text="📦 Коробочное страхование", callback_data="product:vtbpm_box")
        b.button(text="🚗 Автокредиты", callback_data="product:vtbpm_auto")
        b.button(text="💰 Вклады", callback_data="product:vtbpm_dep")
        b.button(text="💳 Дебетовые карты", callback_data="product:vtbpm_dbt")
    elif bank == "gpb" and segment == "premium":
        b.button(text="📦 Пакет услуг (Привлечение)", callback_data="product:gpbp_pkg_att")
        b.button(text="📦 Пакет услуг (Удержание)", callback_data="product:gpbp_pkg_ret")
        b.button(text="🛡 ИСЖ", callback_data="product:gpbp_isj")
        b.button(text="🛡 НСЖ", callback_data="product:gpbp_nsj")
        b.button(text="💼 ДУ", callback_data="product:gpbp_du")
        b.button(text="🏦 ПДС", callback_data="product:gpbp_pds")
        b.button(text="📄 Дисконтная облигация", callback_data="product:gpbp_dbond")
        b.button(text="🏢 ЗПИФ", callback_data="product:gpbp_zpif")
        b.button(text="💧 Денежный рынок", callback_data="product:gpbp_mmkt")
        b.button(text="💳 Зарубежные карты", callback_data="product:gpbp_fcard")
    else:
        b.button(text="🏦 ПДС", callback_data="product:pds")
        b.button(text="🛡 НСЖ", callback_data="product:nsj")
        b.button(text="📈 ОПИФ", callback_data="product:opif")
        b.button(text="🥇 ОМС (металлические счета)", callback_data="product:oms")
        b.button(text="⚡ Стратегия (автоследование)", callback_data="product:strategy")
        b.button(text="💼 Портфель (диверсификация)", callback_data="product:portfolio")
    b.button(text="◀️ Назад", callback_data=back_cb)
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _cohort_kb(back_cb: str = "setup:back:product"):
    b = InlineKeyboardBuilder()
    b.button(text="🧑 Молодой (до 35)", callback_data="cohort:young")
    b.button(text="👔 Средний возраст (35–50)", callback_data="cohort:middle")
    b.button(text="🧓 Взрослый (50–60)", callback_data="cohort:adult")
    b.button(text="👴 Пенсионер (60+)", callback_data="cohort:pensioner")
    b.button(text="◀️ Назад", callback_data=back_cb)
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(1, 1, 1, 1, 2)
    return b.as_markup()


def _dialog_kb():
    b = InlineKeyboardBuilder()
    b.button(text="💡 Подсказка", callback_data="dialog:hint")
    b.button(text="🏁 Завершить", callback_data="dialog:end")
    b.button(text="🏠 Меню", callback_data="back_to_menu")
    b.adjust(2, 1)
    return b.as_markup()


# ── Back navigation ──────────────────────────────────────────────────────────

@router.callback_query(F.data == "setup:back:scenario")
async def back_to_scenario(callback: CallbackQuery, state: FSMContext):
    await state.set_state(Training.choosing_scenario)
    await callback.message.edit_text("Выберите тип клиента:", reply_markup=_scenario_kb())
    await callback.answer()


@router.callback_query(F.data == "setup:back:mode")
async def back_to_mode(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    scenario = data.get("scenario", "deposit")
    label = "Оформление депозита" if scenario == "deposit" else "Другая операция"
    await state.set_state(Training.choosing_mode)
    await callback.message.edit_text(
        f"Сценарий: <b>{label}</b>\n\nЧто хотите отработать?",
        parse_mode="HTML",
        reply_markup=_mode_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "setup:back:stage")
async def back_to_stage(callback: CallbackQuery, state: FSMContext):
    await state.set_state(Training.choosing_stage)
    await callback.message.edit_text("Выберите этап для отработки:", reply_markup=_stage_kb())
    await callback.answer()


@router.callback_query(F.data == "setup:back:product")
async def back_to_product(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    mode = data.get("mode", "full")
    bank = data.get("bank")
    segment = data.get("segment")
    back_cb = "setup:back:stage" if mode == "stage" else "setup:back:mode"
    await state.set_state(Training.choosing_product)
    await callback.message.edit_text(
        "Какой продукт будете предлагать?",
        reply_markup=_product_kb(bank, segment, back_cb),
    )
    await callback.answer()


@router.callback_query(F.data == "setup:back:cohort")
async def back_to_cohort(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    mode = data.get("mode", "full")
    target_stage = data.get("target_stage")
    if mode == "identify":
        back_cb = "setup:back:mode"
    elif target_stage == "greeting":
        back_cb = "setup:back:stage"
    else:
        back_cb = "setup:back:product"
    await state.set_state(Training.choosing_cohort)
    await callback.message.edit_text("Выберите когортную группу клиента:", reply_markup=_cohort_kb(back_cb))
    await callback.answer()


@router.callback_query(F.data == "setup:back:difficulty")
async def back_to_difficulty(callback: CallbackQuery, state: FSMContext):
    await state.set_state(Training.choosing_difficulty)
    await callback.message.edit_text("Выберите уровень сложности клиента:", reply_markup=_difficulty_kb())
    await callback.answer()


# ── Flow ─────────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "start_training")
async def start_training(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if user_id not in ADMIN_IDS:
        if not await is_subscribed(user_id):
            used = await get_free_messages_used(user_id)
            if used >= 2:
                from handlers.payment import show_paywall
                await callback.answer()
                await callback.message.edit_text(
                    "🔒 <b>Пробный период завершён</b>\n\n"
                    "Вы уже использовали бесплатные сообщения. Для продолжения оформите подписку:",
                    parse_mode="HTML",
                )
                await show_paywall(callback.message)
                return
    prev = await state.get_data()
    bank = prev.get("bank")
    segment = prev.get("segment")
    await state.clear()
    if bank:
        await state.update_data(bank=bank, segment=segment)
    await callback.message.edit_text("Выберите тип клиента:", reply_markup=_scenario_kb())
    await state.set_state(Training.choosing_scenario)
    await callback.answer()


@router.callback_query(Training.choosing_scenario, F.data.startswith("scenario:"))
async def choose_scenario(callback: CallbackQuery, state: FSMContext):
    scenario = callback.data.split(":")[1]
    await state.update_data(scenario=scenario)
    label = "Оформление депозита" if scenario == "deposit" else "Другая операция"
    await callback.message.edit_text(
        f"Сценарий: <b>{label}</b>\n\nЧто хотите отработать?",
        parse_mode="HTML",
        reply_markup=_mode_kb(),
    )
    await state.set_state(Training.choosing_mode)
    await callback.answer()


@router.callback_query(Training.choosing_mode, F.data.startswith("mode:"))
async def choose_mode(callback: CallbackQuery, state: FSMContext):
    mode = callback.data.split(":")[1]
    await state.update_data(mode=mode)

    data = await state.get_data()
    bank = data.get("bank")
    segment = data.get("segment")

    if mode == "full":
        await state.update_data(target_stage="full")
        await callback.message.edit_text(
            "Полная встреча\n\nКакой продукт планируете предложить клиенту?",
            reply_markup=_product_kb(bank, segment, "setup:back:mode"),
        )
        await state.set_state(Training.choosing_product)
    elif mode == "identify":
        await state.update_data(target_stage="full", product=None)
        await callback.message.edit_text(
            "🔍 <b>Подбор продукта</b>\n\n"
            "Продукт не задан заранее — вы должны <b>выявить потребность</b> клиента "
            "и самостоятельно определить, что ему подойдёт.\n\n"
            "Выберите когортную группу клиента:",
            parse_mode="HTML",
            reply_markup=_cohort_kb("setup:back:mode"),
        )
        await state.set_state(Training.choosing_cohort)
    elif mode == "objection":
        await state.update_data(target_stage="objections")
        await callback.message.edit_text(
            "💬 <b>Отработка возражения</b>\n\nКакой продукт будете предлагать?",
            parse_mode="HTML",
            reply_markup=_product_kb(bank, segment, "setup:back:mode"),
        )
        await state.set_state(Training.choosing_product)
    else:
        await callback.message.edit_text("Выберите этап для отработки:", reply_markup=_stage_kb())
        await state.set_state(Training.choosing_stage)
    await callback.answer()


@router.callback_query(Training.choosing_stage, F.data.startswith("stage:"))
async def choose_stage(callback: CallbackQuery, state: FSMContext):
    stage = callback.data.split(":")[1]
    await state.update_data(target_stage=stage)

    if stage == "greeting":
        await state.update_data(product=None)
        await callback.message.edit_text("Выберите когортную группу клиента:", reply_markup=_cohort_kb("setup:back:stage"))
        await state.set_state(Training.choosing_cohort)
    else:
        stage_labels = {
            "needs": "Выявление потребности",
            "presentation": "Презентация продукта",
            "objections": "Отработка возражений",
            "closing": "Закрытие сделки",
        }
        stg_data = await state.get_data()
        stg_bank = stg_data.get("bank")
        stg_segment = stg_data.get("segment")
        await callback.message.edit_text(
            f"Этап: <b>{stage_labels.get(stage, stage)}</b>\n\nКакой продукт будете предлагать?",
            parse_mode="HTML",
            reply_markup=_product_kb(stg_bank, stg_segment, "setup:back:stage"),
        )
        await state.set_state(Training.choosing_product)
    await callback.answer()


@router.callback_query(Training.choosing_product, F.data.startswith("product:"))
async def choose_product(callback: CallbackQuery, state: FSMContext):
    product = callback.data.split(":")[1]
    await state.update_data(product=product)
    await callback.message.edit_text("Выберите когортную группу клиента:", reply_markup=_cohort_kb())
    await state.set_state(Training.choosing_cohort)
    await callback.answer()


@router.callback_query(Training.choosing_cohort, F.data.startswith("cohort:"))
async def choose_cohort(callback: CallbackQuery, state: FSMContext):
    cohort = callback.data.split(":")[1]
    await state.update_data(cohort=cohort)
    await callback.message.edit_text(
        "Выберите уровень сложности клиента:",
        reply_markup=_difficulty_kb(),
    )
    await state.set_state(Training.choosing_difficulty)
    await callback.answer()


@router.callback_query(Training.choosing_difficulty, F.data.startswith("difficulty:"))
async def choose_difficulty(callback: CallbackQuery, state: FSMContext):
    difficulty = callback.data.split(":")[1]
    await state.update_data(difficulty=difficulty)
    data = await state.get_data()

    cohort = data["cohort"]
    mode = data["mode"]

    # In identify mode: randomly assign a hidden product the client's situation maps to
    hidden_product = None
    if mode == "identify":
        from prompts.templates import IDENTIFY_SITUATIONS
        identify_pool = list(IDENTIFY_SITUATIONS.keys())
        hidden_product = random.choice(identify_pool)
        await state.update_data(hidden_product=hidden_product)

    profile = generate_client(
        cohort, data["scenario"],
        bank=data.get("bank", "alpha"),
        segment=data.get("segment", "mass"),
    )
    await state.update_data(client_profile=profile, messages=[], msg_count=0)

    await upsert_user(callback.from_user.id, callback.from_user.username, callback.from_user.first_name)
    session_id = await create_session(
        user_id=callback.from_user.id,
        scenario=data["scenario"],
        mode=mode,
        stage=data["target_stage"],
        product=data.get("product"),
        cohort=cohort,
        client_profile=profile,
    )
    await state.update_data(session_id=session_id)

    await callback.message.edit_text("⏳ Подбираю клиента и фото...")

    photo_urls = await fetch_photos(cohort, profile["gender"])
    await state.update_data(photo_urls=photo_urls)

    formatted_balance = f"{profile['balance']:,}".replace(",", " ")
    products_line = (
        f"🏦 <b>Продукты:</b> {profile['products']}"
        if profile.get("products")
        else "🏦 <b>Продукты:</b> нет банковских карт"
    )
    mood_emoji = _MOOD_EMOJI.get(profile["mood"], "😶")

    difficulty_labels = {"easy": "😊 Лёгкий", "medium": "😐 Средний", "hard": "😤 Сложный"}
    difficulty_label = difficulty_labels.get(difficulty, difficulty)

    card = (
        f"👤 <b>Карточка клиента</b>\n\n"
        f"<b>{profile['name']}</b>, {profile['age']} лет\n"
        f"💰 <b>На счёте/депозите:</b> {formatted_balance} руб.\n"
        f"{products_line}\n\n"
        f"👁 <i>{profile['appearance']}</i>\n"
        f"{mood_emoji} <b>Настроение:</b> {profile['mood']}\n\n"
        f"📋 <b>Цель визита:</b> {profile['purpose']}\n\n"
        f"⚙️ <b>Сложность:</b> {difficulty_label}"
    )

    if photo_urls:
        try:
            await callback.message.answer_photo(photo=photo_urls[0], caption=card, parse_mode="HTML")
            await callback.message.delete()
        except Exception:
            await callback.message.edit_text(card, parse_mode="HTML")
    else:
        await callback.message.edit_text(card, parse_mode="HTML")

    stage = data["target_stage"]
    product = data.get("product")

    if mode == "objection":
        await callback.message.edit_text(
            "💬 Выберите возражение для отработки:",
            reply_markup=_objection_kb(),
        )
        await state.set_state(Training.choosing_objection)
        await callback.answer()
        return

    if mode == "identify":
        await callback.message.answer(
            "🔍 <b>Режим: Подбор продукта</b>\n\n"
            "Задавайте вопросы, выявляйте потребности клиента "
            "и определите, какой продукт ему подойдёт.\n"
            "<i>Правильный ответ будет раскрыт в итоговой оценке.</i>",
            parse_mode="HTML",
        )
    else:
        prior_context = build_prior_stages_context(profile, stage, product)
        if prior_context:
            stage_label = STAGE_NAMES.get(stage, stage)
            await callback.message.answer(
                f"📋 <b>Контекст встречи</b>\n\n"
                f"<i>{prior_context}</i>\n\n"
                f"➡️ Ваша задача сейчас: <b>{stage_label}</b>",
                parse_mode="HTML",
            )

    try:
        opening = await get_opening_message(profile, stage, product, difficulty, mode, hidden_product)
    except Exception as e:
        await callback.message.answer(f"❌ Ошибка AI: {e}")
        return

    messages = [{"role": "client", "content": opening}]
    await state.update_data(messages=messages)
    await update_messages(session_id, messages)

    await callback.message.answer(
        f"🗣 <b>Клиент говорит:</b>\n\n<i>«{opening}»</i>\n\n"
        f"🎙 Ваш ответ (голос или текст):",
        parse_mode="HTML",
        reply_markup=_dialog_kb(),
    )
    await state.set_state(Training.in_dialog)
    await callback.answer()


@router.callback_query(Training.choosing_objection, F.data.startswith("objection:"))
async def choose_objection(callback: CallbackQuery, state: FSMContext):
    idx = int(callback.data.split(":")[1])
    _, objection_text = OBJECTIONS[idx]
    await state.update_data(objection_text=objection_text)
    data = await state.get_data()

    profile = data["client_profile"]
    stage = data["target_stage"]
    product = data.get("product")
    difficulty = data.get("difficulty", "medium")
    session_id = data["session_id"]

    await callback.message.answer(
        f"💬 <b>Возражение клиента:</b>\n<i>«{objection_text}»</i>\n\n"
        f"Вам предстоит его отработать. Клиент сейчас произнесёт это возражение.\n"
        f"🎙 Ответьте голосом или текстом:",
        parse_mode="HTML",
    )

    try:
        opening = await get_opening_message(profile, stage, product, difficulty, "objection", None, objection_text)
    except Exception as e:
        await callback.message.answer(f"❌ Ошибка AI: {e}")
        return

    messages = [{"role": "client", "content": opening}]
    await state.update_data(messages=messages)
    await update_messages(session_id, messages)

    await callback.message.answer(
        f"🗣 <b>Клиент говорит:</b>\n\n<i>«{opening}»</i>\n\n"
        f"🎙 Ваш ответ (голос или текст):",
        parse_mode="HTML",
        reply_markup=_dialog_kb(),
    )
    await state.set_state(Training.in_dialog)
    await callback.answer()
