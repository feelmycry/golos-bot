from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, WebAppInfo, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import MINIAPP_URL, ADMIN_IDS
from services.db import upsert_user, get_user_stats, get_user_session_detail, game_link_mentor
from services.miniapp_auth import create_token
from services.subscription import create_referral, is_subscribed

router = Router()

_COHORT_LABELS = {
    "young": "Молодой (до 35)",
    "middle": "Средний возраст (35–50)",
    "adult": "Взрослый (50–60)",
    "pensioner": "Пенсионер (60+)",
}

_STAGE_LABELS = {
    "greeting": "Приветствие",
    "needs": "Выявление потребности",
    "presentation": "Презентация",
    "objections": "Возражения",
    "closing": "Закрытие сделки",
    "full": "Полная встреча",
}


def _bank_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🟢 Сбер", callback_data="bank:sber")
    b.button(text="🔴 Альфа", callback_data="bank:alpha")
    b.button(text="🔵 ВТБ", callback_data="bank:vtb")
    b.button(text="🟡 ГПБ", callback_data="bank:gpb")
    b.adjust(1)
    return b.as_markup()


_REPLY_TEXTS = {
    "🎯 Тренировка",
    "📰 Анализ новостей",
    "📈 Анализ акций",
    "📚 Обучение",
    "👨‍🏫 Учитель",
    "🎮 Игра",
    "🗂 База знаний",
    "📖 Литература",
    "👶 Для детей",
    "💳 Оплатить",
    "🆘 Поддержка",
}


def _reply_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎯 Тренировка"),   KeyboardButton(text="📰 Анализ новостей")],
            [KeyboardButton(text="📈 Анализ акций"), KeyboardButton(text="📚 Обучение")],
            [KeyboardButton(text="👨‍🏫 Учитель"),      KeyboardButton(text="🎮 Игра")],
            [KeyboardButton(text="🗂 База знаний"),  KeyboardButton(text="📖 Литература"), KeyboardButton(text="👶 Для детей")],
            [KeyboardButton(text="💳 Оплатить"),     KeyboardButton(text="🆘 Поддержка")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите раздел или задайте вопрос...",
    )


def _segment_kb(bank: str):
    b = InlineKeyboardBuilder()
    b.button(text="👥 Массовый сегмент", callback_data=f"segment:mass:{bank}")
    b.button(text="💎 Премиальный сегмент", callback_data=f"segment:premium:{bank}")
    b.button(text="◀️ Назад", callback_data="role:employee")
    b.adjust(1)
    return b.as_markup()


_BANK_NAMES = {"sber": "Сбер", "alpha": "Альфа", "vtb": "ВТБ", "gpb": "ГПБ"}


def _main_kb(user_id: int = 0, miniapp_token: str = ""):
    b = InlineKeyboardBuilder()
    b.button(text="❓ Как пользоваться ботом", callback_data="help:guide")
    b.button(text="🎯 Тренировка", callback_data="start_training")
    b.button(text="📰 Анализ новостей", callback_data="news:menu")
    b.button(text="📈 Анализ акций", callback_data="stock:start")
    b.button(text="📚 Обучение", callback_data="learning:menu")
    b.button(text="👨‍🏫 Учитель", callback_data="teacher:start")
    b.button(text="🎮 Игра", callback_data="game:open")
    b.button(text="🗂 База знаний", callback_data="kb:menu")
    b.button(text="💳 Оплатить бота", callback_data="pay:menu")
    b.button(text="🆘 Поддержка", callback_data="support:menu")
    b.button(text="📚 Литература", callback_data="lit:menu")
    b.button(text="👶 Инвестиции для детей", callback_data="kids:menu")
    if MINIAPP_URL and user_id in ADMIN_IDS:
        url = f"{MINIAPP_URL}?t={miniapp_token}" if miniapp_token else MINIAPP_URL
        b.button(text="🎮 Играть", web_app=WebAppInfo(url=url))
    b.adjust(1)
    return b.as_markup()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, command: CommandObject = None):
    await state.clear()
    await upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name)

    args = command.args if command else None

    if args and args.startswith("ref_"):
        try:
            referrer_id = int(args[4:])
        except ValueError:
            referrer_id = None
        if referrer_id:
            created = await create_referral(referrer_id, message.from_user.id)
            if created:
                await message.answer(
                    "🎁 <b>Вам доступна скидка 10%!</b>\n\n"
                    "Друг пригласил вас в бот — вы получили скидку 10% на оплату "
                    "любого одного модуля. Используйте её в разделе <b>💳 Оплатить бота</b>.",
                    parse_mode="HTML",
                )
                try:
                    friend_name = message.from_user.first_name or "Ваш друг"
                    await message.bot.send_message(
                        referrer_id,
                        f"🎉 <b>{friend_name} зарегистрировался по вашей ссылке!</b>\n\n"
                        f"Вы получили скидку <b>10%</b> на оплату любого одного модуля. "
                        f"Используйте её в разделе <b>💳 Оплатить бота</b>.",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
        # fall through to normal start menu

    elif args and args.startswith("duel_"):
        try:
            duel_id = int(args[5:])
        except ValueError:
            duel_id = None
        if duel_id:
            import json as _json
            from services.db import game_join_duel, game_get_duel
            joined = await game_join_duel(duel_id, message.from_user.id)
            if joined:
                duel = await game_get_duel(duel_id)
                questions = _json.loads(duel["questions_json"])
                await state.update_data(
                    duel_id=duel_id, duel_questions=questions, duel_idx=0, duel_score=0,
                    is_opponent=True,
                )
                from handlers.game import _send_duel_question
                await _send_duel_question(message, state, questions, 0, edit=False)
                return
            else:
                await message.answer("❌ Дуэль не найдена или уже начата.")
                # fall through to normal start

    elif args and args.startswith("mentor_"):
        try:
            mentor_id = int(args[7:])
        except ValueError:
            mentor_id = None
        if mentor_id is None:
            await message.answer("❌ Неверная ссылка наставника.")
            # fall through to normal start
        if mentor_id:
            linked = await game_link_mentor(mentor_id, message.from_user.id)
            if linked:
                await message.answer(
                    f"👨‍🏫 Наставник привязан! Теперь когда ты отвечаешь верно — наставник получает бонус XP.",
                    parse_mode="HTML",
                )
                try:
                    await message.bot.send_message(
                        mentor_id,
                        f"🎉 {message.from_user.first_name or 'Новый игрок'} принял твоё наставничество!"
                    )
                except Exception:
                    pass
            else:
                await message.answer("❌ Ссылка недействительна или ты уже привязан к наставнику.")
        # fall through to normal start menu

    elif args and args.startswith("coop_"):
        try:
            session_id = int(args[5:])
        except ValueError:
            session_id = None
        if session_id:
            from services.db import game_join_coop, game_get_coop
            import json as _json
            joined = await game_join_coop(session_id, message.from_user.id)
            if joined:
                sess = await game_get_coop(session_id)
                quest = _json.loads(sess["quest_json"])
                b_coop = InlineKeyboardBuilder()
                b_coop.button(text="▶️ Ответить", callback_data=f"game:coop_answer:{session_id}")
                b_coop.adjust(1)
                await message.answer(
                    f"🤝 <b>Совместный квест!</b>\n\n<b>{quest['question']}</b>\n\nНажми чтобы ответить:",
                    parse_mode="HTML", reply_markup=b_coop.as_markup(),
                )
                # Notify initiator
                try:
                    await message.bot.send_message(
                        sess["initiator_id"],
                        f"🤝 {message.from_user.first_name or 'Партнёр'} принял совместный квест! Отвечай!"
                    )
                except Exception:
                    pass
                return
            else:
                await message.answer("❌ Сессия не найдена или уже начата.")
        # fall through to normal start menu

    name = message.from_user.first_name or "Коллега"
    await message.answer(
        f"Привет, {name}! 👋\n\nВыберите ваш банк:",
        parse_mode="HTML",
        reply_markup=_bank_kb(),
    )


@router.message(Command("admin"))
async def cmd_admin_denied(message: Message):
    await message.answer("❌ У вас нет доступа к этой команде.")


@router.message(Command("myid"))
async def cmd_myid(message: Message):
    await message.answer(f"Твой Telegram ID: <code>{message.from_user.id}</code>", parse_mode="HTML")


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext):
    prev = await state.get_data()
    bank = prev.get("bank")
    segment = prev.get("segment")
    if bank:
        bank_name = _BANK_NAMES.get(bank, bank)
        segment_name = "Массовый" if segment == "mass" else "Премиальный"
        await message.answer(
            f"≡ <b>Меню</b> · {bank_name} · {segment_name} сегмент",
            parse_mode="HTML",
            reply_markup=_reply_kb(),
        )
    else:
        await message.answer("🏦 Сначала выберите банк:", reply_markup=_bank_kb())


@router.message(F.text.in_(_REPLY_TEXTS))
async def handle_reply_menu(message: Message, state: FSMContext):
    t = message.text
    prev = await state.get_data()
    bank, segment = prev.get("bank"), prev.get("segment")

    if "Тренировка" in t:
        from handlers.setup import _scenario_kb
        from states.training import Training
        user_id = message.from_user.id
        if user_id not in ADMIN_IDS:
            stats = await get_user_stats(user_id)
            if stats["total"] > 0 and not await is_subscribed(user_id):
                from handlers.payment import _show_pay_menu
                await _show_pay_menu(message, user_id, edit=False)
                return
        await state.clear()
        if bank:
            await state.update_data(bank=bank, segment=segment)
        await state.set_state(Training.choosing_scenario)
        await message.answer("Выберите тип клиента:", reply_markup=_scenario_kb())

    elif "Анализ новостей" in t:
        from handlers.news_analysis import _news_main_kb
        from states.news_analysis import NewsAnalysis
        await state.clear()
        if bank:
            await state.update_data(bank=bank, segment=segment)
        await state.set_state(NewsAnalysis.choosing_category)
        await message.answer(
            "📰 <b>Анализ новостей</b>\n\nВыберите категорию:",
            parse_mode="HTML",
            reply_markup=_news_main_kb(),
        )

    elif "Анализ акций" in t:
        from states.stocks import StocksState
        await state.set_state(StocksState.waiting_input)
        b = InlineKeyboardBuilder()
        b.button(text="◀️ Главное меню", callback_data="back_to_menu")
        await message.answer(
            "🔍 <b>Анализ акций</b>\n\nВведите тикер или название компании:\n"
            "<i>Например: SBER, Газпром, Лукойл, YNDX</i>",
            parse_mode="HTML",
            reply_markup=b.as_markup(),
        )

    elif "Обучение" in t:
        from handlers.learning import _get_course, _MOD_LABELS, _MOD_PRODUCT
        from services.subscription import is_product_subscribed
        course = _get_course()
        kb = InlineKeyboardBuilder()
        is_admin = message.from_user.id in ADMIN_IDS
        for mod in course["modules"]:
            icon, label = _MOD_LABELS.get(mod["id"], ("📚", mod["level"]))
            product = _MOD_PRODUCT.get(mod["id"])
            has_access = True
            if product and not is_admin:
                has_access = await is_product_subscribed(message.from_user.id, product)
            if has_access:
                kb.button(text=f"{icon} {label}", callback_data=f"learn:mod:{mod['id']}")
        kb.button(text="🔒 Открыть доступ к курсам", callback_data="pay:menu")
        kb.button(text="◀️ Главное меню", callback_data="back_to_menu")
        kb.adjust(1)
        await message.answer(
            "📚 <b>Обучение</b>\n\nВыберите модуль:",
            parse_mode="HTML",
            reply_markup=kb.as_markup(),
        )

    elif "Учитель" in t:
        from states.teacher import Teacher
        from handlers.teacher import _teacher_kb
        await state.clear()
        await state.update_data(bank=bank, segment=segment, t_history=[])
        await state.set_state(Teacher.in_chat)
        await message.answer(
            "👨‍🏫 <b>Режим Учителя</b>\n\n"
            "Задавайте любые вопросы по фондовому рынку, инвестициям и макроэкономике. "
            "Получите подробный ответ с объяснениями и примерами.\n\n"
            "Запоминаю весь диалог и учитываю ваши ошибки.\n\n"
            "📄 <b>Файлы</b> — PDF, Excel, Word, PPTX\n"
            "🔗 <b>Ссылки</b> — пришлите URL статьи\n"
            "🎙 <b>Голосовые</b> — спросите голосом",
            parse_mode="HTML",
            reply_markup=_teacher_kb(),
        )

    elif "Игра" in t:
        from handlers.game import (
            game_get_or_create_player, game_update_streak, game_set_onboarded,
            parse_level, xp_bar, LEVEL_UNLOCKS, streak_label, _get_today_events,
            _game_main_kb, _HOWTOPLAY_TEXT,
        )
        await state.clear()
        player = await game_get_or_create_player(message.from_user.id)
        if not player.get("onboarded", 1):
            await game_set_onboarded(message.from_user.id)
            b = InlineKeyboardBuilder()
            b.button(text="🚀 Начать играть!", callback_data="game:open")
            b.adjust(1)
            await message.answer(_HOWTOPLAY_TEXT, parse_mode="HTML", reply_markup=b.as_markup())
            return
        streak = await game_update_streak(message.from_user.id)
        level, xp_in, xp_need = parse_level(player["xp"])
        bar = xp_bar(xp_in, xp_need)
        unlock = LEVEL_UNLOCKS.get(level, "")
        unlock_line = f"\n🎁 <b>{unlock}</b>" if unlock else ""
        hints = player.get("hint_charges", 0)
        boosts = player.get("xp_boost_charges", 0)
        inv_line = ""
        if hints or boosts:
            parts = []
            if hints:
                parts.append(f"💡 Подсказок: {hints}")
            if boosts:
                parts.append(f"⚡ Бустов XP: {boosts}")
            inv_line = "\n" + " · ".join(parts)
        events = _get_today_events()
        events_line = "\n".join(f"  {ev['emoji']} {ev['text']}" for ev in events)
        text = (
            f"🎮 <b>ИНВЕСТОР: ВОСХОЖДЕНИЕ</b>\n"
            f"<i>Стань легендой фондового рынка России</i>\n\n"
            f"🎖️ Уровень <b>{level}</b> | XP: {xp_in}/{xp_need}\n"
            f"[{bar}]{unlock_line}\n"
            f"💰 ИнвестРубли: <b>{player['coins']:,}</b>"
            f"{streak_label(streak)}"
            f"{inv_line}\n\n"
            f"📰 <b>События дня:</b>\n{events_line}\n\n"
            f"Выбери действие:"
        )
        await message.answer(text, parse_mode="HTML", reply_markup=_game_main_kb())

    elif "Оплатить" in t:
        from handlers.payment import _show_pay_menu
        await _show_pay_menu(message, message.from_user.id, edit=False)

    elif "Поддержка" in t:
        from handlers.support import _support_menu_kb
        await state.clear()
        await message.answer(
            "🆘 <b>Поддержка</b>\n\nВыберите тему обращения:",
            parse_mode="HTML",
            reply_markup=_support_menu_kb(),
        )

    elif "База знаний" in t:
        await message.answer(
            "🚧 <b>База знаний</b>\n\nРаздел в разработке — скоро появятся материалы по действующим продуктам.",
            parse_mode="HTML",
        )

    elif "Литература" in t:
        from handlers.literature import _lit_main_kb
        if message.from_user.id in ADMIN_IDS:
            from states.literature import Literature
            await state.set_state(Literature.main_menu)
            await message.answer(
                "📚 <b>Литература</b>\n\nВыберите действие:",
                parse_mode="HTML",
                reply_markup=_lit_main_kb(),
            )
        else:
            await message.answer(
                "🚧 <b>Литература</b>\n\nРаздел в разработке — скоро появится!",
                parse_mode="HTML",
            )

    elif "Для детей" in t:
        await message.answer(
            "🚧 <b>Инвестиции для детей</b>\n\nРаздел в разработке — скоро появится!",
            parse_mode="HTML",
        )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    prev = await state.get_data()
    bank = prev.get("bank")
    segment = prev.get("segment")
    await state.clear()
    if bank:
        await state.update_data(bank=bank, segment=segment)
    token = create_token(message.from_user.id)
    await message.answer("Сессия сброшена. Выберите действие:", reply_markup=_main_kb(message.from_user.id, token or ""))


@router.callback_query(F.data == "role:employee")
async def role_employee(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.edit_text(
        "🏦 <b>Выберите банк:</b>",
        parse_mode="HTML",
        reply_markup=_bank_kb(),
    )


@router.callback_query(F.data.startswith("bank:"))
async def bank_select(callback: CallbackQuery, state: FSMContext):
    bank = callback.data[len("bank:"):]
    if bank not in _BANK_NAMES:
        await callback.answer()
        return
    await callback.answer()
    bank_name = _BANK_NAMES[bank]
    await callback.message.edit_text(
        f"🏦 <b>{bank_name}</b> — выберите сегмент:",
        parse_mode="HTML",
        reply_markup=_segment_kb(bank),
    )


@router.callback_query(F.data.startswith("segment:"))
async def segment_select(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer()
        return
    segment = parts[1]
    bank = parts[2]
    bank_name = _BANK_NAMES.get(bank, bank)
    segment_name = "Массовый" if segment == "mass" else "Премиальный"
    await state.update_data(bank=bank, segment=segment)
    await callback.answer()
    token = create_token(callback.from_user.id)
    await callback.message.edit_text(
        f"✅ <b>{bank_name} · {segment_name} сегмент</b>\n\nВыберите раздел:",
        parse_mode="HTML",
        reply_markup=_main_kb(callback.from_user.id, token or ""),
    )
    await callback.message.answer(
        "Разделы также доступны через кнопки меню 👇",
        reply_markup=_reply_kb(),
    )


@router.callback_query(F.data == "back_to_menu")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    prev = await state.get_data()
    bank = prev.get("bank")
    segment = prev.get("segment")
    await state.clear()
    if bank:
        await state.update_data(bank=bank, segment=segment)
    name = callback.from_user.first_name or "Коллега"
    token = create_token(callback.from_user.id)
    await callback.message.edit_text(
        f"Привет, {name}! Выберите действие:",
        reply_markup=_main_kb(callback.from_user.id, token or ""),
    )
    await callback.answer()


@router.callback_query(F.data == "check_sub")
async def check_subscription(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    name = callback.from_user.first_name or "Коллега"
    token = create_token(callback.from_user.id)
    await callback.message.edit_text(
        f"✅ Подписка подтверждена! Добро пожаловать, {name}!\n\n"
        f"Это тренажёр по продажам инвестиционных продуктов и помощник по анализу новостей.\n\n"
        f"Помогу отработать навыки продаж по:\n"
        f"• НСЖ\n• ПДС\n• ОПИФ\n• ОМС\n• Стратегии автоследования\n\n"
        f"Отвечай <b>голосовыми сообщениями</b> — я распознаю, проанализирую и отвечу как настоящий клиент.",
        parse_mode="HTML",
        reply_markup=_main_kb(callback.from_user.id, token or ""),
    )
    await callback.answer("✅ Добро пожаловать!")


@router.callback_query(F.data == "help:guide")
async def show_help_guide(callback: CallbackQuery):
    await callback.answer()
    text = (
        "❓ <b>Как пользоваться ботом</b>\n\n"

        "🎯 <b>Тренировка</b>\n"
        "Симулятор диалога с клиентом. Выберите тип операции, режим, продукт и уровень сложности — "
        "и отвечайте голосовыми сообщениями. Бот распознаёт речь, анализирует ответ "
        "и реагирует как настоящий клиент. В конце — оценка и обратная связь тренера.\n\n"

        "📰 <b>Анализ новостей</b>\n"
        "Загружает актуальные финансовые новости и с помощью AI объясняет, "
        "как они влияют на рынок и продукты.\n\n"

        "🌅 <b>Рыночный брифинг</b>\n"
        "Быстрый обзор текущей ситуации: курсы валют (USD, EUR, CNY), "
        "индексы (MOEX, S&amp;P 500), нефть, золото.\n\n"

        "📈 <b>Анализ акций</b>\n"
        "Введите тикер акции — бот покажет мультипликаторы, дивиденды, "
        "историю финансов и AI-анализ компании. Требует подписки.\n\n"

        "📚 <b>Обучение</b>\n"
        "Курс по инвестициям: три уровня сложности.\n"
        "• <b>Базовый</b> — основы инвестиций, продукты, терминология\n"
        "• <b>Средний</b> — фундаментальный анализ, мультипликаторы, отчётность\n"
        "• <b>Профессиональный</b> — DCF, деривативы, M&amp;A, управление рисками\n"
        "Каждый урок заканчивается тестом и начисляет XP.\n\n"

        "👨‍🏫 <b>Учитель</b>\n"
        "Персональный AI-преподаватель по фондовому рынку, инвестициям и макроэкономике. "
        "Задавайте любые вопросы — получите подробный ответ с примерами. "
        "Бот запоминает весь диалог, учитывает и исправляет ваши ошибки. "
        "Принимает файлы (PDF, Excel, Word, PPTX) и ссылки на статьи для анализа.\n\n"

        "🎮 <b>Игра</b>\n"
        "Обучающая RPG-игра: выполняйте задания, собирайте пассивный доход, "
        "участвуйте в дуэлях и командных квестах, занимайте места в лиге.\n\n"

        "💳 <b>Оплатить бота</b>\n"
        "Управляйте доступом: оплатите тренировки, уровни обучения или анализ акций. "
        "Здесь же — реферальная программа: приведи друга и получите скидку 10%.\n\n"

        "🆘 <b>Поддержка</b>\n"
        "Напишите нам, если что-то не работает или есть вопросы."
    )
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Главное меню", callback_data="back_to_menu")
    b.adjust(1)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())


@router.callback_query(F.data == "learning:stub")
async def learning_stub(callback: CallbackQuery):
    await callback.answer("🚧 Раздел в разработке — скоро появится!", show_alert=True)


@router.callback_query(F.data == "kb:menu")
async def kb_menu(callback: CallbackQuery):
    await callback.answer(
        "🚧 База знаний в разработке.\n\nСкоро здесь появятся материалы по действующим продуктам.",
        show_alert=True,
    )


@router.callback_query(F.data == "kids:menu")
async def kids_menu(callback: CallbackQuery):
    await callback.answer(
        "🚧 Инвестиции для детей — раздел в разработке.\n\nСкоро появится!",
        show_alert=True,
    )


_PRODUCT_LABELS = {
    "pds": "ПДС",
    "nsj": "НСЖ",
    "opif": "ОПИФ",
    "oms": "ОМС",
    "strategy": "Стратегия",
    "portfolio": "Портфель",
    "identify": "Подбор продукта",
    # ВТБ Премиум
    "vtbpp_pkg": "ВТБ Привилегия (удержание)",
    "vtbpp_opifdu": "ВТБ ОПИФ и ДУ",
    "vtbpp_isj_sg": "ВТБ ИСЖ Согаз",
    "vtbpp_isj_rg": "ВТБ ИСЖ РГС",
    "vtbpp_pds": "ВТБ ПДС",
    "vtbpp_sov": "ВТБ СОВ",
    "vtbpp_liq": "ВТБ Фонд ликвидности",
    "vtbpp_metals": "ВТБ Монеты и слитки",
    # ВТБ Масс
    "vtbpm_uk": "ВТБ Продукты УК",
    "vtbpm_isj": "ВТБ ИСЖ",
    "vtbpm_nsj": "ВТБ НСЖ",
    "vtbpm_pds": "ВТБ ПДС",
    "vtbpm_box": "ВТБ Коробочное страх.",
    "vtbpm_auto": "ВТБ Автокредит",
    "vtbpm_dep": "ВТБ Вклады",
    "vtbpm_dbt": "ВТБ Дебет. карты",
    # ГПБ Премиум
    "gpbp_pkg_att": "ГПБ Пакет (привлечение)",
    "gpbp_pkg_ret": "ГПБ Пакет (удержание)",
    "gpbp_isj": "ГПБ ИСЖ",
    "gpbp_nsj": "ГПБ НСЖ",
    "gpbp_du": "ГПБ ДУ",
    "gpbp_pds": "ГПБ ПДС",
    "gpbp_dbond": "ГПБ Дисконт. облигация",
    "gpbp_zpif": "ГПБ ЗПИФ",
    "gpbp_mmkt": "ГПБ Денежный рынок",
    "gpbp_fcard": "ГПБ Зарубежные карты",
}

_MODE_LABELS = {
    "full": "Полная встреча",
    "stage": "Конкретный этап",
    "identify": "Подбор продукта",
    "objection": "Отработка возражения",
}


def _score_bar(score: float | None) -> str:
    if score is None:
        return "—"
    filled = round(score)
    return "█" * filled + "░" * (10 - filled) + f" {score}/10"


@router.callback_query(F.data == "show_stats")
async def show_stats(callback: CallbackQuery):
    stats = await get_user_stats(callback.from_user.id)

    avg = stats.get("avg_score")
    avg_str = f"{avg}/10" if avg else "—"
    lines = [
        f"📊 <b>Ваша статистика тренировок</b>\n",
        f"Сессий завершено: <b>{stats['completed']}</b> из {stats['total']}",
        f"Средний балл: <b>{avg_str}</b>",
    ]

    if stats["by_product"]:
        lines.append("\n<b>По продуктам:</b>")
        for row in stats["by_product"]:
            label = _PRODUCT_LABELS.get(row.get("product", ""), row.get("product", "—"))
            done = int(row.get("completed") or 0)
            sc = row.get("avg_score")
            sc_str = f"  ср. балл <b>{sc}/10</b>" if sc else ""
            lines.append(f"• {label}: {done} сессий{sc_str}")

    if stats["by_stage"]:
        lines.append("\n<b>По этапам:</b>")
        for row in stats["by_stage"]:
            label = _STAGE_LABELS.get(row.get("stage", ""), row.get("stage", "—"))
            done = int(row.get("completed") or 0)
            lines.append(f"• {label}: {done} завершено")

    if stats["total"] == 0:
        lines.append("\nПока нет ни одной сессии. Начните первую тренировку!")

    b = InlineKeyboardBuilder()
    b.button(text="🎯 Тренировка", callback_data="start_training")
    if stats["completed"] > 0:
        b.button(text="📋 История сессий", callback_data="stats:history")
    b.button(text="◀️ Назад", callback_data="back_to_menu")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data == "stats:history")
async def show_session_history(callback: CallbackQuery):
    stats = await get_user_stats(callback.from_user.id)
    sessions = stats.get("recent_sessions", [])

    if not sessions:
        await callback.answer("История пуста", show_alert=True)
        return

    b = InlineKeyboardBuilder()
    for s in sessions:
        product = _PRODUCT_LABELS.get(s.get("product") or "", "—")
        stage = _STAGE_LABELS.get(s.get("stage") or "", "—")
        sc = s.get("score")
        sc_str = f" | {sc}/10" if sc else ""
        date_str = (s.get("completed_at") or "")[:10]
        b.button(
            text=f"{date_str} {stage} · {product}{sc_str}",
            callback_data=f"stats:session:{s['id']}",
        )
    b.button(text="◀️ Назад к статистике", callback_data="show_stats")
    b.adjust(1)

    await callback.message.edit_text(
        "📋 <b>История завершённых сессий</b>\n\nНажмите на сессию для просмотра оценки тренера:",
        parse_mode="HTML",
        reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("stats:session:"))
async def show_session_detail(callback: CallbackQuery):
    session_id = int(callback.data.split(":")[-1])
    session = await get_user_session_detail(session_id, callback.from_user.id)

    if not session:
        await callback.answer("Сессия не найдена", show_alert=True)
        return

    stage = _STAGE_LABELS.get(session.get("stage") or "", "—")
    product = _PRODUCT_LABELS.get(session.get("product") or "", "—")
    mode = _MODE_LABELS.get(session.get("mode") or "", "—")
    sc = session.get("score")
    date_str = (session.get("completed_at") or "")[:16].replace("T", " ")
    feedback = session.get("final_feedback") or "Оценка не сохранена."

    header = (
        f"📋 <b>Сессия #{session_id}</b>\n"
        f"📅 {date_str}\n"
        f"🎯 {mode} · {stage} · {product}\n"
        f"⭐ Балл: <b>{sc}/10</b>\n\n" if sc else
        f"📋 <b>Сессия #{session_id}</b>\n"
        f"📅 {date_str}\n"
        f"🎯 {mode} · {stage} · {product}\n\n"
    )

    b = InlineKeyboardBuilder()
    b.button(text="◀️ К истории", callback_data="stats:history")
    b.adjust(1)

    text = header + feedback
    if len(text) > 4096:
        text = text[:4050] + "…"

    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()
