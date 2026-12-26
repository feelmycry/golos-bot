from __future__ import annotations

import html
import hashlib
import json
import math
import random
from datetime import datetime, date, timedelta

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.db import (
    game_get_or_create_player,
    game_get_location_progress,
    game_get_completed_quests,
    game_save_quest_result,
    game_collect_income,
    game_update_streak,
    game_buy_shares,
    game_sell_shares,
    game_use_hint,
    game_use_xp_boost,
    game_add_shop_item,
    game_update_daily_task,
    game_get_daily_progress,
    game_claim_daily_reward,
    game_get_leaderboard,
    game_get_player_rank,
    game_get_achievements,
    game_grant_achievement,
    game_add_weekly_xp,
    game_get_weekly_leaderboard,
    game_get_weekly_rank,
    game_get_my_weekly_xp,
    game_get_completed_scenarios,
    game_save_scenario_result,
    game_get_streak_reminder_users,
    game_mark_streak_reminded,
    game_apply_legendary_penalty,
    game_create_guild,
    game_join_guild,
    game_get_my_guild,
    game_leave_guild,
    game_get_guild_leaderboard,
    game_get_guild_members,
    game_create_duel,
    game_get_duel,
    game_join_duel,
    game_save_duel_result,
    game_get_duel_by_challenger,
    game_update_player,
    game_link_mentor,
    game_get_mentor,
    game_get_mentees,
    game_add_mentor_bonus,
    game_create_coop,
    game_join_coop,
    game_get_coop,
    game_save_coop_answer,
    game_set_onboarded,
)
from states.game import GameState, GuildState

router = Router()

# ── XP / Level ────────────────────────────────────────────────────────────────

_LEVEL_BASE = 100
_LEVEL_MULT = 1.5

LEVEL_UNLOCKS: dict[int, str] = {
    2:  "📊 Открыта Биржа ценных бумаг",
    3:  "🛒 Открыт Магазин бустов",
    5:  "🔵 Новая локация скоро: ГАЗПРОМ-ПЛАЗА",
    8:  "🟡 Новая локация скоро: ЯНДЕКС-КАМПУС",
    10: "🏆 Статус «Младший аналитик»",
    15: "💎 Статус «Аналитик рынка»",
    20: "🦅 Статус «Легенда Мосбиржи»",
}


def xp_for_level(level: int) -> int:
    return int(_LEVEL_BASE * (_LEVEL_MULT ** (level - 1)))


def parse_level(total_xp: int) -> tuple[int, int, int]:
    level, xp = 1, total_xp
    while True:
        needed = xp_for_level(level)
        if xp < needed:
            return level, xp, needed
        xp -= needed
        level += 1


def xp_bar(xp_in: int, xp_needed: int, width: int = 10) -> str:
    filled = math.floor((xp_in / xp_needed) * width) if xp_needed else 0
    return "█" * filled + "░" * (width - filled)


def streak_multiplier(streak: int) -> float:
    """Бонус +10% XP за каждые 7 дней серии, максимум +50%."""
    return 1.0 + min(streak // 7, 5) * 0.10


def streak_label(streak: int) -> str:
    if streak == 0:
        return ""
    mult = streak_multiplier(streak)
    bonus = f" (+{int((mult - 1) * 100)}% XP)" if mult > 1.0 else ""
    fires = "🔥" * min(streak // 7 + 1, 5)
    if streak == 1:
        return "\n🌅 <b>Серия дней начата!</b> Заходи каждый день — серия растёт и даёт бонус XP."
    return f"\n{fires} <b>Серия дней: {streak} дн.{bonus}</b>"


# ── Биржа / Stock exchange ─────────────────────────────────────────────────────

STOCK_CONFIG: dict[str, dict] = {
    "sber":    {"ticker": "SBER", "base_price": 300, "name": "Сбербанк"},
    "lukoil":  {"ticker": "LKOH", "base_price": 500, "name": "ЛУКОЙЛ"},
    "gazprom": {"ticker": "GAZP", "base_price": 150, "name": "Газпром"},
    "yandex":  {"ticker": "YNDX", "base_price": 400, "name": "Яндекс"},
    "magnit":  {"ticker": "MGNT", "base_price": 600, "name": "Магнит"},
    "novatek": {"ticker": "NVTK", "base_price": 800, "name": "Новатэк"},
    "apple":  {"ticker": "AAPL", "base_price": 180,  "name": "Apple"},
    "tesla":  {"ticker": "TSLA", "base_price": 250,  "name": "Tesla"},
    "amazon": {"ticker": "AMZN", "base_price": 175,  "name": "Amazon"},
}


DAILY_TASKS: dict[str, dict] = {
    "quests_3":    {"desc": "Пройди 3 квеста",               "type": "complete_quests",  "target": 3,   "coins": 200, "xp": 100},
    "correct_5":   {"desc": "Дай 5 правильных ответов",      "type": "correct_answers",  "target": 5,   "coins": 250, "xp": 150},
    "collect_200": {"desc": "Собери 200 ИР пассивного дохода","type": "collect_income",   "target": 200, "coins": 300, "xp": 80},
    "buy_stock":   {"desc": "Купи акцию на Бирже",           "type": "buy_stock",        "target": 1,   "coins": 150, "xp": 120},
    "visit_exchange":{"desc":"Зайди на Биржу",               "type": "visit_exchange",   "target": 1,   "coins": 100, "xp": 50},
    "quests_5":    {"desc": "Пройди 5 квестов",              "type": "complete_quests",  "target": 5,   "coins": 400, "xp": 200},
    "correct_10":  {"desc": "Дай 10 правильных ответов",     "type": "correct_answers",  "target": 10,  "coins": 500, "xp": 300},
}


def _get_today_tasks() -> list[str]:
    h = int(hashlib.sha256(date.today().isoformat().encode()).hexdigest()[:8], 16)
    import random
    rng = random.Random(h)
    return rng.sample(list(DAILY_TASKS.keys()), 3)


def _time_until_reset() -> str:
    now = datetime.utcnow()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    delta = tomorrow - now
    h, m = delta.seconds // 3600, (delta.seconds % 3600) // 60
    return f"{h}ч {m}мин"


def _stock_price(loc_id: str, base: int, for_date: date | None = None, apply_event: bool = True) -> int:
    d = for_date or date.today()
    h = int(hashlib.sha256(f"{d.isoformat()}:{loc_id}".encode()).hexdigest()[:8], 16)
    pct = 85 + (h % 31)  # 85%–115% от базы
    price = max(1, int(base * pct / 100))
    if apply_event and for_date is None:
        price = max(1, int(price * _get_event_modifier(loc_id)))
    return price


def _stock_info(loc_id: str) -> tuple[int, float]:
    """Возвращает (цена_сегодня, изменение_в_%)."""
    cfg = STOCK_CONFIG.get(loc_id)
    if not cfg:
        return 0, 0.0
    today = _stock_price(loc_id, cfg["base_price"])
    yesterday = _stock_price(loc_id, cfg["base_price"], date.today() - timedelta(days=1))
    change = (today - yesterday) / yesterday * 100
    return today, change


# ── Будущие локации (показываем на карте как locked) ─────────────────────────

FUTURE_LOCATIONS = [
    {"name": "СЕВЕРСТАЛЬ-ФОРЖ",   "emoji": "⚙️", "sector": "Металлургия",          "min_level": 15},
    {"name": "АЛРОСА-КРИСТАЛЛ",   "emoji": "💎", "sector": "Алмазы",               "min_level": 18},
    {"name": "НОРНИКЕЛЬ-СИТИ",    "emoji": "🏗️", "sector": "Цветная металлургия",  "min_level": 20},
    {"name": "РОСНЕФТЬ-АРЕНА",    "emoji": "🔴", "sector": "Нефть и газ",          "min_level": 25},
]

# ── Достижения ───────────────────────────────────────────────────────────────

ACHIEVEMENTS: dict[str, dict] = {
    "first_quest":  {"name": "Первый шаг",      "emoji": "🌱", "desc": "Пройди первый квест",              "coins": 100,  "xp": 50,   "type": "quests_total",   "target": 1},
    "quests_10":    {"name": "Разогрев",         "emoji": "🔥", "desc": "10 квестов пройдено",             "coins": 200,  "xp": 100,  "type": "quests_total",   "target": 10},
    "quests_30":    {"name": "Аналитик",         "emoji": "📊", "desc": "30 квестов пройдено",             "coins": 500,  "xp": 250,  "type": "quests_total",   "target": 30},
    "quests_60":    {"name": "Стратег",          "emoji": "🧠", "desc": "60 квестов пройдено",             "coins": 1000, "xp": 500,  "type": "quests_total",   "target": 60},
    "quests_all":   {"name": "Легенда рынка",    "emoji": "🦅", "desc": "Все квесты пройдены",             "coins": 3000, "xp": 1500, "type": "quests_total",   "target": 90},
    "streak_7":     {"name": "Неделя",           "emoji": "📅", "desc": "7 дней серии",                    "coins": 150,  "xp": 75,   "type": "streak",         "target": 7},
    "streak_30":    {"name": "Месяц",            "emoji": "🌙", "desc": "30 дней серии",                   "coins": 1000, "xp": 500,  "type": "streak",         "target": 30},
    "first_stock":  {"name": "Инвестор",         "emoji": "💹", "desc": "Купи первую акцию на бирже",      "coins": 200,  "xp": 100,  "type": "stocks_owned",   "target": 1},
    "diversify":    {"name": "Диверсификация",   "emoji": "🎯", "desc": "Владей акциями 3 компаний",       "coins": 500,  "xp": 200,  "type": "companies_owned","target": 3},
    "rich":         {"name": "Богач",            "emoji": "💰", "desc": "Накопи 10 000 ИР",                "coins": 500,  "xp": 200,  "type": "coins",          "target": 10000},
    "level_5":      {"name": "Ученик",           "emoji": "📚", "desc": "Достигни уровня 5",               "coins": 300,  "xp": 0,    "type": "level",          "target": 5},
    "level_10":     {"name": "Эксперт",          "emoji": "🎓", "desc": "Достигни уровня 10",              "coins": 1000, "xp": 0,    "type": "level",          "target": 10},
    "scenario_1":   {"name": "Продавец",         "emoji": "🤝", "desc": "Пройди первый сценарий продаж",   "coins": 200,  "xp": 100,  "type": "scenarios_done", "target": 1},
    "scenario_all": {"name": "Мастер продаж",    "emoji": "🏆", "desc": "Пройди все сценарии",             "coins": 2000, "xp": 1000, "type": "scenarios_done", "target": 15},
    "daily_3":      {"name": "Дисциплина",       "emoji": "✅", "desc": "Выполни все 3 задания дня",       "coins": 300,  "xp": 150,  "type": "daily_claimed",  "target": 3},
}


# ── Рыночные события ──────────────────────────────────────────────────────────

MARKET_EVENTS: list[dict] = [
    # ── Сбербанк ─────────────────────────────────────────────────────────────
    {"id": "sber_dividend",     "company": "sber",    "text": "💌 Сбер объявил дивиденды выше ожиданий аналитиков",            "modifier": 1.10, "emoji": "📈"},
    {"id": "sber_rate_up",      "company": "sber",    "text": "⚡ ЦБ повысил ключевую ставку — банковский сектор под давлением", "modifier": 0.92, "emoji": "📉"},
    {"id": "sber_ai",           "company": "sber",    "text": "🤖 Сбер представил нейросеть GigaChat нового поколения",         "modifier": 1.08, "emoji": "📈"},
    {"id": "sber_profit",       "company": "sber",    "text": "💎 Рекордная чистая прибыль Сбера за квартал — ₽450 млрд",       "modifier": 1.12, "emoji": "📈"},
    {"id": "sber_mortgage",     "company": "sber",    "text": "🏠 Ипотечный портфель Сбера вырос на 23% — рост доходов",        "modifier": 1.07, "emoji": "📈"},
    {"id": "sber_pay",          "company": "sber",    "text": "📱 СберПэй захватил 31% рынка эквайринга в России",              "modifier": 1.09, "emoji": "📈"},
    {"id": "sber_provision",    "company": "sber",    "text": "⚠️ Сбер нарастил резервы по проблемным кредитам на 18%",          "modifier": 0.94, "emoji": "📉"},
    {"id": "sber_fine",         "company": "sber",    "text": "🏦 ЦБ выписал Сберу штраф за нарушение регуляторных норм",       "modifier": 0.95, "emoji": "📉"},
    {"id": "sber_forex",        "company": "sber",    "text": "💱 Рост курса доллара снизил валютную прибыль Сбера",             "modifier": 0.93, "emoji": "📉"},
    {"id": "sber_buyback",      "company": "sber",    "text": "🔄 Сбер объявил об обратном выкупе акций на ₽50 млрд",           "modifier": 1.06, "emoji": "📈"},
    # ── ЛУКОЙЛ ──────────────────────────────────────────────────────────────
    {"id": "lukoil_oil_up",     "company": "lukoil",  "text": "🛢️ Нефть Brent взлетела до $98 — нефтяной сектор в плюсе",      "modifier": 1.12, "emoji": "📈"},
    {"id": "lukoil_oil_down",   "company": "lukoil",  "text": "📦 ОПЕК+ резко увеличивает добычу — нефть дешевеет",              "modifier": 0.90, "emoji": "📉"},
    {"id": "lukoil_buyback",    "company": "lukoil",  "text": "💰 Лукойл запустил байбэк акций — акционерная стоимость растёт",  "modifier": 1.07, "emoji": "📈"},
    {"id": "lukoil_refinery",   "company": "lukoil",  "text": "🏭 Новый нефтеперерабатывающий завод Лукойла введён в эксплуатацию", "modifier": 1.08, "emoji": "📈"},
    {"id": "lukoil_dividend",   "company": "lukoil",  "text": "💸 Лукойл выплатил рекордные дивиденды — ₽900 на акцию",         "modifier": 1.11, "emoji": "📈"},
    {"id": "lukoil_india",      "company": "lukoil",  "text": "🇮🇳 Крупный долгосрочный контракт на поставку нефти в Индию",     "modifier": 1.10, "emoji": "📈"},
    {"id": "lukoil_capex",      "company": "lukoil",  "text": "📉 Лукойл сократил инвестиционную программу на 15%",               "modifier": 0.94, "emoji": "📉"},
    {"id": "lukoil_embargo",    "company": "lukoil",  "text": "🚫 ЕС ввёл новый потолок цен на российскую нефть",                "modifier": 0.91, "emoji": "📉"},
    {"id": "lukoil_eco_fine",   "company": "lukoil",  "text": "🌿 Экологический штраф за разлив нефти — $200 млн",               "modifier": 0.95, "emoji": "📉"},
    {"id": "lukoil_east",       "company": "lukoil",  "text": "🏔️ Открыто крупное нефтяное месторождение в Восточной Сибири",   "modifier": 1.09, "emoji": "📈"},
    # ── Газпром ──────────────────────────────────────────────────────────────
    {"id": "gazprom_gas_up",    "company": "gazprom", "text": "⚡ Цены на природный газ в Азии бьют исторический рекорд",        "modifier": 1.09, "emoji": "📈"},
    {"id": "gazprom_route",     "company": "gazprom", "text": "🔵 Газопровод Сила Сибири вышел на максимальную мощность",        "modifier": 1.06, "emoji": "📈"},
    {"id": "gazprom_ndpi",      "company": "gazprom", "text": "💸 Государство повысило НДПИ для Газпрома — прибыль снизится",    "modifier": 0.88, "emoji": "📉"},
    {"id": "gazprom_turkey",    "company": "gazprom", "text": "🇹🇷 Газпром открыл новый экспортный маршрут через Турцию",        "modifier": 1.08, "emoji": "📈"},
    {"id": "gazprom_lng",       "company": "gazprom", "text": "🧊 Новый завод по сжижению газа запущен в коммерческую эксплуатацию", "modifier": 1.10, "emoji": "📈"},
    {"id": "gazprom_china",     "company": "gazprom", "text": "🇨🇳 Подписан 20-летний контракт на поставку газа в Китай",        "modifier": 1.11, "emoji": "📈"},
    {"id": "gazprom_export_cut","company": "gazprom", "text": "📉 Экспорт Газпрома в Европу снизился ещё на 25%",                "modifier": 0.90, "emoji": "📉"},
    {"id": "gazprom_winter",    "company": "gazprom", "text": "🌨️ Аномальные морозы в Азии разогнали спрос на газ",             "modifier": 1.09, "emoji": "📈"},
    {"id": "gazprom_debt",      "company": "gazprom", "text": "⚠️ Долговая нагрузка Газпрома достигла 10-летнего максимума",      "modifier": 0.93, "emoji": "📉"},
    {"id": "gazprom_storage",   "company": "gazprom", "text": "🏦 Газпром заполнил хранилища до рекордного уровня — дефицит риск снижается", "modifier": 1.07, "emoji": "📈"},
    # ── Яндекс ───────────────────────────────────────────────────────────────
    {"id": "yandex_results",    "company": "yandex",  "text": "🟡 Яндекс отчитался: выручка +37% — значительно выше прогноза",  "modifier": 1.13, "emoji": "📈"},
    {"id": "yandex_gpt",        "company": "yandex",  "text": "🤖 Релиз YandexGPT 4.0 вызвал технологический ажиотаж на рынке", "modifier": 1.08, "emoji": "📈"},
    {"id": "yandex_rival",      "company": "yandex",  "text": "⚔️ Конкурент запустил поисковую систему с ИИ-ассистентом",        "modifier": 0.94, "emoji": "📉"},
    {"id": "yandex_taxi",       "company": "yandex",  "text": "🚕 Яндекс Go запустился в 15 новых городах — охват 80% России",   "modifier": 1.09, "emoji": "📈"},
    {"id": "yandex_market",     "company": "yandex",  "text": "🛒 GMV Яндекс Маркета вырос в 2.3 раза год к году",              "modifier": 1.12, "emoji": "📈"},
    {"id": "yandex_ads",        "company": "yandex",  "text": "📢 Рекламная выручка Яндекса +31% — клиенты возвращаются",        "modifier": 1.10, "emoji": "📈"},
    {"id": "yandex_cloud",      "company": "yandex",  "text": "☁️ Яндекс Облако выиграло крупный тендер ФНС на ₽8 млрд",        "modifier": 1.08, "emoji": "📈"},
    {"id": "yandex_regulation", "company": "yandex",  "text": "⚖️ Роскомнадзор начал расследование алгоритмов поиска Яндекса",   "modifier": 0.95, "emoji": "📉"},
    {"id": "yandex_restructure","company": "yandex",  "text": "🔀 Реструктуризация холдинга Яндекса вызвала распродажу акций",   "modifier": 0.91, "emoji": "📉"},
    {"id": "yandex_autonomous", "company": "yandex",  "text": "🚗 Беспилотное такси Яндекса получило федеральную лицензию",      "modifier": 1.07, "emoji": "📈"},
    # ── Магнит ───────────────────────────────────────────────────────────────
    {"id": "magnit_inflation",  "company": "magnit",  "text": "🛒 Продовольственная инфляция 9% — трафик в дискаунтеры рекордный", "modifier": 1.07, "emoji": "📈"},
    {"id": "magnit_lfl",        "company": "magnit",  "text": "📊 LFL-продажи Магнита +13% — лучший квартал за 5 лет",           "modifier": 1.09, "emoji": "📈"},
    {"id": "magnit_rival",      "company": "magnit",  "text": "🏪 Wildberries открывает продуктовые магазины по всей России",     "modifier": 0.93, "emoji": "📉"},
    {"id": "magnit_pharmacy",   "company": "magnit",  "text": "💊 Аптечная сеть Магнита принесла +35% дополнительной выручки",   "modifier": 1.08, "emoji": "📈"},
    {"id": "magnit_expansion",  "company": "magnit",  "text": "🏗️ Магнит открыл 600 новых магазинов за квартал",                "modifier": 1.10, "emoji": "📈"},
    {"id": "magnit_label",      "company": "magnit",  "text": "🏷️ Доля собственных торговых марок превысила 43% — маржа растёт", "modifier": 1.09, "emoji": "📈"},
    {"id": "magnit_online",     "company": "magnit",  "text": "📦 Онлайн-доставка Магнита выросла в 3.5 раза за год",            "modifier": 1.11, "emoji": "📈"},
    {"id": "magnit_rent",       "company": "magnit",  "text": "🏢 Стоимость аренды торговых площадей выросла на 22% — давление на маржу", "modifier": 0.94, "emoji": "📉"},
    {"id": "magnit_fas",        "company": "magnit",  "text": "⚖️ ФАС требует снизить торговую наценку по ряду позиций",          "modifier": 0.92, "emoji": "📉"},
    {"id": "magnit_dixy",       "company": "magnit",  "text": "🤝 Магнит завершил интеграцию сети «Дикси» — синергия ₽12 млрд",  "modifier": 1.07, "emoji": "📈"},
    # ── НОВАТЭК ──────────────────────────────────────────────────────────────
    {"id": "novatek_tanker",    "company": "novatek", "text": "❄️ Новый арктический танкер-газовоз «Кристоф де Маржери» введён в строй", "modifier": 1.11, "emoji": "📈"},
    {"id": "novatek_china",     "company": "novatek", "text": "🇨🇳 НОВАТЭК подписал 15-летний контракт на поставку СПГ в Китай",  "modifier": 1.10, "emoji": "📈"},
    {"id": "novatek_sanction",  "company": "novatek", "text": "🚫 США ввели новые санкции против арктических СПГ-проектов",       "modifier": 0.87, "emoji": "📉"},
    {"id": "novatek_lng_price", "company": "novatek", "text": "⚡ Спотовые цены на СПГ в Азии выросли на 28% за месяц",           "modifier": 1.12, "emoji": "📈"},
    {"id": "novatek_arctic2",   "company": "novatek", "text": "🏔️ Второй терминал Арктик СПГ-2 прошёл испытания и готов к работе", "modifier": 1.09, "emoji": "📈"},
    {"id": "novatek_partner",   "company": "novatek", "text": "🤝 НОВАТЭК привлёк азиатских партнёров вместо ушедших западных",   "modifier": 1.08, "emoji": "📈"},
    {"id": "novatek_record",    "company": "novatek", "text": "📊 Рекордный квартальный объём производства СПГ — 23 млн тонн",    "modifier": 1.10, "emoji": "📈"},
    {"id": "novatek_ice",       "company": "novatek", "text": "🧊 Аномальный ледостав задержал 4 танкера — поставки срываются",   "modifier": 0.92, "emoji": "📉"},
    {"id": "novatek_europe",    "company": "novatek", "text": "🇪🇺 Европа возобновляет закупки российского СПГ через посредников", "modifier": 1.11, "emoji": "📈"},
    {"id": "novatek_tax",       "company": "novatek", "text": "💸 Правительство ввело новый экспортный налог на доходы от СПГ",   "modifier": 0.93, "emoji": "📉"},
]


def _get_today_events() -> list[dict]:
    """Детерминированно выбирает 5 уникальных рыночных событий на сегодня.

    Алгоритм гарантирует равномерную ротацию: события из одного пула сортируются
    по хэшу (дата + id) и берутся первые 5 — разные каждый день.
    """
    today = date.today().isoformat()
    import random
    rng = random.Random(int(hashlib.sha256(f"events:{today}".encode()).hexdigest()[:8], 16))
    # Shuffle full pool and pick 5 — with 60 events each item repeats ~1/12 days
    return rng.sample(MARKET_EVENTS, 5)


def _get_event_modifier(loc_id: str) -> float:
    """Возвращает множитель цены акции с учётом рыночного события."""
    for ev in _get_today_events():
        if ev["company"] == loc_id:
            return ev["modifier"]
    return 1.0


# ── Сценарии продаж ──────────────────────────────────────────────────────────

SALES_SCENARIOS: list[dict] = [
    # ── НСЖ ──
    {
        "id": "nszh_vs_deposit", "product": "НСЖ",
        "title": "НСЖ vs депозит",
        "client": "👩 Клиент (45 лет, менеджер):",
        "objection": "«Зачем мне НСЖ? Лучше просто положу деньги на депозит — там всё понятно и без рисков.»",
        "options": [
            "«Депозит — хороший выбор, но НСЖ сочетает накопление И страховую защиту семьи в одном продукте.»",
            "«Депозит — это прошлый век. НСЖ приносит больше дохода.»",
            "«Вы правы, депозит проще. Но давайте я всё равно расскажу про НСЖ на всякий случай.»",
        ],
        "correct": 0,
        "explanation": "Правильный ответ — подчеркнуть уникальное сочетание функций НСЖ: накопление + страховая защита. Депозит не защищает семью при потере кормильца. Нельзя обесценивать депозит или навязывать продукт без учёта потребности.",
        "xp": 200, "coins": 150,
    },
    {
        "id": "nszh_early_exit", "product": "НСЖ",
        "title": "Страх досрочного расторжения",
        "client": "👨 Клиент (38 лет, предприниматель):",
        "objection": "«А что если мне понадобятся деньги раньше срока? Я слышал, при расторжении теряешь всё.»",
        "options": [
            "«Нет, не всё — вы получаете выкупную сумму. Но главное: НСЖ создаёт защищённый резерв, который сложнее потратить импульсивно.»",
            "«Да, это риск. Поэтому инвестируйте только деньги, которые точно не понадобятся.»",
            "«Не переживайте, можете расторгнуть в любой момент без потерь.»",
        ],
        "correct": 0,
        "explanation": "Нужно честно объяснить механику выкупной суммы И переформулировать «минус» в плюс: долгосрочная дисциплина — это цель. Нельзя вводить клиента в заблуждение или запугивать его.",
        "xp": 180, "coins": 130,
    },
    {
        "id": "nszh_insurance", "product": "НСЖ",
        "title": "«Страховка мне не нужна»",
        "client": "👨 Клиент (52 года, госслужащий):",
        "objection": "«Я здоровый человек, страховка — пустая трата денег. Мне нужно просто накопить.»",
        "options": [
            "«Именно так многие думают до того момента, пока страховой случай не происходит. Страховка в НСЖ — это гарантия, что накопления достигнут цели даже при форс-мажоре.»",
            "«Тогда давайте посмотрим ОПИФ — там нет страховки и чистое накопление.»",
            "«Страховка занимает небольшую часть взноса, можно её не учитывать.»",
        ],
        "correct": 0,
        "explanation": "Страховая составляющая — не просто расход, а защита цели накопления. Если уйти на ОПИФ без выявления ценности страхования, клиент не получит подходящий продукт. Недооценивать страховку тоже нельзя.",
        "xp": 170, "coins": 120,
    },
    # ── ПДС ──
    {
        "id": "pds_deduction", "product": "ПДС",
        "title": "Налоговый вычет по ПДС",
        "client": "👩 Клиент (41 год, врач):",
        "objection": "«Я слышала про налоговый вычет, но не понимаю как это работает. Это реально выгодно?»",
        "options": [
            "«Да! Государство возвращает 13% от взноса до 400 000 руб/год — это до 52 000 рублей живыми деньгами ежегодно. Плюс работодатель может добавлять взносы.»",
            "«Вычет есть, но он небольшой — всего 13%. Главная ценность ПДС в другом.»",
            "«Вычет получить сложно, нужно подавать декларацию. Давайте лучше обсудим другие продукты.»",
        ],
        "correct": 0,
        "explanation": "Налоговый вычет — одно из главных преимуществ ПДС. Нужно говорить конкретными цифрами: до 52 000 руб/год — это мощный аргумент. Занижать выгоду или усложнять нельзя.",
        "xp": 190, "coins": 140,
    },
    {
        "id": "pds_lock", "product": "ПДС",
        "title": "«15 лет — слишком долго»",
        "client": "👨 Клиент (35 лет, инженер):",
        "objection": "«Что значит 15 лет? Я не хочу замораживать деньги на такой срок.»",
        "options": [
            "«Понимаю. Именно поэтому ПДС подходит для пенсионного горизонта — а параллельно можно держать ликвидные инструменты для текущих задач. Это не все деньги, а часть долгосрочного плана.»",
            "«15 лет — это минимум, зато потом получите большую сумму.»",
            "«Можно выйти раньше, просто потеряете часть государственного взноса.»",
        ],
        "correct": 0,
        "explanation": "Долгосрочность — особенность, а не недостаток. Нужно вписать ПДС в общий финансовый план клиента, где есть и ликвидные инструменты. Нельзя замалчивать ограничения и нельзя пугать клиента.",
        "xp": 185, "coins": 135,
    },
    {
        "id": "pds_vs_npf", "product": "ПДС",
        "title": "ПДС vs НПФ",
        "client": "👩 Клиент (48 лет, бухгалтер):",
        "objection": "«Чем ПДС отличается от обычного НПФ? Зачем платить банку, если НПФ тоже копит на пенсию?»",
        "options": [
            "«ПДС отличается государственным софинансированием до 36 000 руб/год и налоговым вычетом — это прямые государственные деньги, которых нет в классическом НПФ.»",
            "«НПФ и ПДС — практически одно и то же, разница только в названии.»",
            "«НПФ более надёжен, у нас ПДС — это скорее дополнение.»",
        ],
        "correct": 0,
        "explanation": "Ключевое преимущество ПДС — государственное софинансирование и вычет. Это прямая дополнительная доходность, которой нет в стандартном НПФ. Нельзя приравнивать или занижать продукт.",
        "xp": 195, "coins": 145,
    },
    # ── ОПИФ ──
    {
        "id": "opif_risk", "product": "ОПИФ",
        "title": "«Это же риски»",
        "client": "👨 Клиент (30 лет, программист):",
        "objection": "«ОПИФ — это же как акции, можно потерять всё. Я не готов к такому риску.»",
        "options": [
            "«ОПИФ диверсифицирован по десяткам бумаг, и управляет им профессиональный команда. Риск есть, но он меньше чем у отдельных акций. Давайте подберём фонд под ваш профиль риска.»",
            "«Совершенно верно, риски высокие. Давайте лучше рассмотрим депозит.»",
            "«ОПИФ абсолютно надёжен — управляющая компания гарантирует доход.»",
        ],
        "correct": 0,
        "explanation": "Нужно корректно объяснить диверсификацию и роль профессионального управления — это снижает риск по сравнению с самостоятельными инвестициями. Нельзя гарантировать доход или уходить к другому продукту без работы с возражением.",
        "xp": 175, "coins": 125,
    },
    {
        "id": "opif_when_sell", "product": "ОПИФ",
        "title": "«Когда продавать?»",
        "client": "👩 Клиент (44 года, учитель):",
        "objection": "«Окей, купила паи. А когда мне их продавать? Как понять что пора?»",
        "options": [
            "«Ориентируйтесь на цель, а не на рыночный момент. Если копите на квартиру через 5 лет — выходить когда цель достигнута, а не пытаться поймать пик.»",
            "«Продавайте когда рынок вырос на 15-20% — это хорошая доходность.»",
            "«Я не могу давать советы о моменте продажи — это на ваше усмотрение.»",
        ],
        "correct": 0,
        "explanation": "Правильный подход — привязка к цели клиента, а не к рыночному тайминию. Попытки угадать пик — типичная ошибка. Отказ от рекомендации тоже плохой ответ — клиент ждёт помощи.",
        "xp": 180, "coins": 130,
    },
    {
        "id": "opif_min_entry", "product": "ОПИФ",
        "title": "«Сколько нужно для входа?»",
        "client": "👨 Клиент (25 лет, студент):",
        "objection": "«Хочу начать инвестировать, но у меня только 5 000 рублей. ОПИФ вообще мне подходит?»",
        "options": [
            "«Отлично! Многие ОПИФы начинаются от 1 000 рублей, и важно начать с любой суммы. Регулярные небольшие взносы — лучшая стратегия на длинном горизонте.»",
            "«5 000 — маловато для инвестиций. Лучше накопите побольше сначала.»",
            "«Минимальный вход — 100 000 рублей, вам пока не подходит.»",
        ],
        "correct": 0,
        "explanation": "Молодой инвестор с небольшой суммой — ценный долгосрочный клиент. Нельзя отговаривать от инвестиций или давать неверную информацию о пороге входа. Регулярные небольшие взносы — классическая стратегия DCA.",
        "xp": 165, "coins": 115,
    },
    # ── ОМС ──
    {
        "id": "oms_physical", "product": "ОМС",
        "title": "«Хочу физическое золото»",
        "client": "👩 Клиент (60 лет, пенсионер):",
        "objection": "«Я хочу настоящее золото в руках держать, а не какой-то счёт на бумаге.»",
        "options": [
            "«Понимаю желание. ОМС — это золото без физических проблем: нет НДС (18% при покупке слитка!), нет расходов на хранение и страховку, легко купить и продать. Реальный металл обойдётся значительно дороже.»",
            "«Тогда вам лучше сходить в ювелирный магазин.»",
            "«Физическое золото и ОМС — одно и то же, только ОМС удобнее.»",
        ],
        "correct": 0,
        "explanation": "НДС 18% при покупке физических слитков — мощный аргумент в пользу ОМС. Плюс хранение, страховка, сложность продажи. Нельзя отправлять клиента к конкурентам или давать неверную информацию о физическом металле.",
        "xp": 185, "coins": 135,
    },
    {
        "id": "oms_volatility", "product": "ОМС",
        "title": "«Золото нестабильно»",
        "client": "👨 Клиент (50 лет, директор):",
        "objection": "«Я видел как золото падало на 20% за год. Это не защита, это спекуляция.»",
        "options": [
            "«Золото — защита от системных рисков: девальвации, инфляции, геополитики. Краткосрочная волатильность есть, но на горизонте 5-10 лет золото сохраняет покупательную способность. Это 5-15% портфеля, не всё.»",
            "«Вы абсолютно правы, золото непредсказуемо. Давайте рассмотрим депозит.»",
            "«Это было давно. Сейчас золото стабильно растёт.»",
        ],
        "correct": 0,
        "explanation": "Нужно объяснить роль золота в портфеле: защитный актив, диверсификатор, а не спекулятивный инструмент. Оптимальная доля — 5-15%. Нельзя отрицать риски или уходить к другому продукту без работы с возражением.",
        "xp": 190, "coins": 140,
    },
    {
        "id": "oms_nds", "product": "ОМС",
        "title": "Вопрос про НДС",
        "client": "👩 Клиент (37 лет, финансист):",
        "objection": "«Я читала, что при покупке слитков берут НДС, а при ОМС — нет. Это точно так?»",
        "options": [
            "«Совершенно верно! НДС 20% при покупке физического золота в слитках отменён в 2022 году. Но ОМС всё равно выгоднее: нет расходов на хранение, страховку, нет спреда ювелира, мгновенная ликвидность.»",
            "«Да, НДС нет ни там ни там. ОМС просто удобнее.»",
            "«НДС при слитках 18%. ОМС полностью освобождён от налогов.»",
        ],
        "correct": 0,
        "explanation": "НДС на слитки отменён в 2022 году — важно знать актуальные данные. Нужно скорректировать клиента и продолжить аргументацию ОМС через удобство и отсутствие скрытых расходов. Неактуальная информация о налогах подрывает доверие.",
        "xp": 200, "coins": 150,
    },
    # ── Автоследование ──
    {
        "id": "auto_who_manages", "product": "Автоследование",
        "title": "«Кто управляет деньгами?»",
        "client": "👨 Клиент (33 года, маркетолог):",
        "objection": "«Автоследование — это значит робот торгует? Или живой человек? Я хочу понимать кто принимает решения.»",
        "options": [
            "«Стратегией управляет реальный профессиональный трейдер с публичной историей сделок. Вы можете посмотреть его статистику и выбрать среди нескольких авторов с разным стилем торговли.»",
            "«Это алгоритм — он не делает эмоциональных ошибок, поэтому лучше человека.»",
            "«Управляет банк, надёжно и под регулятором.»",
        ],
        "correct": 0,
        "explanation": "Ключевое преимущество автоследования — прозрачность: публичная история автора, проверяемая статистика. Нельзя выдавать алгоритм за живого человека или наоборот, а также приписывать управление банку.",
        "xp": 175, "coins": 125,
    },
    {
        "id": "auto_commission", "product": "Автоследование",
        "title": "«Какие комиссии?»",
        "client": "👩 Клиент (42 года, врач):",
        "objection": "«Я посчитала: комиссия автора + комиссия брокера + налоги съедают всю прибыль. Зачем это?»",
        "options": [
            "«Давайте посчитаем вместе на конкретной стратегии. Если автор показывает 25% годовых, после всех комиссий ~15-18% — это всё равно значительно выше депозита. Ключевой вопрос — выбор стратегии с нужным соотношением доходность/комиссия.»",
            "«Комиссии небольшие, не стоит на них акцентировать.»",
            "«Вы правы, это дорого. Лучше самостоятельно торговать акциями.»",
        ],
        "correct": 0,
        "explanation": "Нужно считать реальный финансовый результат, а не отмахиваться от возражения. Клиент с калькулятором — это хороший клиент. Нельзя занижать комиссии или отговаривать от продукта.",
        "xp": 200, "coins": 150,
    },
    {
        "id": "auto_vs_opif", "product": "Автоследование",
        "title": "Автоследование vs ОПИФ",
        "client": "👨 Клиент (28 лет, аналитик):",
        "objection": "«Чем автоследование лучше ОПИФ? Оба управляются профессионалами, зачем переплачивать?»",
        "options": [
            "«Главное отличие — прозрачность и контроль. В автоследовании вы видите каждую сделку в реальном времени, можете выбрать конкретного автора, выйти когда угодно. ОПИФ — 'чёрный ящик' с ограниченной ликвидностью.»",
            "«ОПИФ надёжнее — он регулируется. Автоследование для тех, кто любит риск.»",
            "«По сути одно и то же, выбирайте что нравится.»",
        ],
        "correct": 0,
        "explanation": "Ключевые отличия: прозрачность каждой сделки, выбор конкретного автора, ликвидность. ОПИФ более регулируем, но менее прозрачен. Нельзя упрощать до 'одно и то же' или запугивать клиента риском.",
        "xp": 190, "coins": 140,
    },
]


# ── Helpers для достижений ────────────────────────────────────────────────────

async def _check_and_grant_achievements(
    user_id: int,
    player: dict,
    loc_progress: dict,
    completed_quests: set,
    scenarios_done: set,
    today_daily: dict,
) -> list[dict]:
    """Проверяет все достижения и выдаёт новые. Возвращает список новых достижений."""
    earned = await game_get_achievements(user_id)
    new_ones = []
    level = parse_level(player["xp"])[0]
    streak = player.get("streak_days", 0) or 0
    coins = player.get("coins", 0)
    total_shares = sum(p.get("shares", 0) for p in loc_progress.values())
    companies_with_shares = sum(1 for p in loc_progress.values() if p.get("shares", 0) > 0)
    quests_done = len(completed_quests)
    daily_claimed = sum(1 for p in today_daily.values() if p.get("claimed", 0))

    checks = {
        "first_quest":  quests_done >= 1,
        "quests_10":    quests_done >= 10,
        "quests_30":    quests_done >= 30,
        "quests_60":    quests_done >= 60,
        "quests_all":   quests_done >= 90,
        "streak_7":     streak >= 7,
        "streak_30":    streak >= 30,
        "first_stock":  total_shares >= 1,
        "diversify":    companies_with_shares >= 3,
        "rich":         coins >= 10000,
        "level_5":      level >= 5,
        "level_10":     level >= 10,
        "scenario_1":   len(scenarios_done) >= 1,
        "scenario_all": len(scenarios_done) >= 15,
        "daily_3":      daily_claimed >= 3,
    }

    for ach_id, condition in checks.items():
        if condition and ach_id not in earned:
            is_new = await game_grant_achievement(user_id, ach_id)
            if is_new:
                ach = ACHIEVEMENTS[ach_id]
                from services.db import game_add_weekly_xp
                from datetime import date as _date
                week_start = (_date.today() - timedelta(days=_date.today().weekday())).isoformat()
                if ach["xp"] > 0:
                    await game_add_weekly_xp(user_id, week_start, ach["xp"])
                async with __import__('aiosqlite').connect(__import__('config').DB_PATH) as db:
                    await db.execute(
                        "UPDATE game_players SET coins = coins + ?, xp = xp + ? WHERE user_id = ?",
                        (ach["coins"], ach["xp"], user_id),
                    )
                    await db.commit()
                new_ones.append(ach)
    return new_ones


# ── Текущая неделя ────────────────────────────────────────────────────────────

def _current_week_start() -> str:
    today = date.today()
    return (today - timedelta(days=today.weekday())).isoformat()


# ── Локации и квесты ──────────────────────────────────────────────────────────

LOCATIONS: dict[str, dict] = {
    "sber": {
        "name": "СБЕР-СИТИ",
        "emoji": "🏦",
        "sector": "Финансы",
        "description": (
            "Крупнейший банк России и Восточной Европы.\n"
            "Основан в 1841 году указом Николая I.\n"
            "Прибыль в 2023 году: <b>1,5 трлн рублей</b>."
        ),
        "income_per_hour": 8,
        "rep_rank": ["Новичок", "Знакомый", "Доверенный", "Партнёр", "Легенда"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 1,
        "quests": [
            {
                "id": "sber_q1",
                "title": "История банка",
                "story": (
                    "Ты только что вошёл в СБЕР-СИТИ. Охранник на входе "
                    "спрашивает у каждого посетителя один вопрос, прежде чем пустить внутрь..."
                ),
                "question": "В каком году был основан Сбербанк?",
                "options": ["1917", "1991", "1841", "1860"],
                "correct": 2,
                "xp": 120, "coins": 80, "rep": 150,
                "explanation": (
                    "Правильно — 1841 год. Именно тогда Николай I подписал Указ "
                    "о создании сберегательных касс. Первым вкладчиком стал надворный советник Кристофари."
                ),
            },
            {
                "id": "sber_q2",
                "title": "Тайна пеликана",
                "story": (
                    "В архивном отделе СБЕР-СИТИ ты находишь старинный документ. "
                    "На нём изображена первая эмблема банка..."
                ),
                "question": "Какое животное было на первой эмблеме Сберкассы России?",
                "options": ["Медведь", "Пеликан", "Орёл", "Лев"],
                "correct": 1,
                "xp": 100, "coins": 60, "rep": 120,
                "explanation": (
                    "Верно — Пеликан! В 1841 году именно пеликан стал символом банка. "
                    "Позже появилась новая эмблема — рог изобилия и пчелиный улей."
                ),
            },
            {
                "id": "sber_q3",
                "title": "Кризис 2008",
                "story": (
                    "Машина времени перенесла тебя в октябрь 2008 года. "
                    "Рынок обрушился. Акции Сбера торгуются по 14 рублей. Твой клиент в панике..."
                ),
                "question": "Что рекомендует грамотный финансовый советник в разгар кризиса?",
                "options": [
                    "Продать всё — рынок будет падать вечно",
                    "Держать позицию, докупить на просадке",
                    "Перевести всё в наличные рубли",
                    "Купить только иностранную валюту",
                ],
                "correct": 1,
                "xp": 200, "coins": 150, "rep": 200,
                "explanation": (
                    "Правильно! В 2008 году акции Сбера стоили 14 рублей. "
                    "К 2021 году они достигли 360 рублей — рост в 25 раз. "
                    "Те, кто держал и докупал в кризис, заработали состояние."
                ),
            },
            {
                "id": "sber_q4",
                "title": "Дивидендный сезон",
                "story": (
                    "Весна 2024 года. Сбер объявляет рекордные дивиденды. "
                    "Клиент спрашивает: стоит ли покупать акции прямо сейчас, до отсечки?"
                ),
                "question": "Что происходит с акцией ПОСЛЕ дивидендной отсечки?",
                "options": [
                    "Цена растёт — все хотят дивиденды",
                    "Цена падает примерно на размер дивиденда",
                    "Цена остаётся неизменной",
                    "Торги приостанавливаются на 3 дня",
                ],
                "correct": 1,
                "xp": 180, "coins": 120, "rep": 180,
                "explanation": (
                    "Верно! После отсечки происходит дивидендный гэп — "
                    "цена акции снижается примерно на размер дивиденда. "
                    "Покупать 'за день до' ради дивидендов невыгодно."
                ),
            },
            {
                "id": "sber_q5",
                "title": "Цифровой гигант",
                "story": (
                    "На презентации тебе показывают экосистему продуктов. "
                    "Сбер давно перестал быть просто банком..."
                ),
                "question": "Какое направление НЕ входит в экосистему Сбера?",
                "options": [
                    "СберЗдоровье (медицина)",
                    "СберМаркет (доставка)",
                    "СберАвиа (авиаперевозки)",
                    "GigaChat (AI-ассистент)",
                ],
                "correct": 2,
                "xp": 150, "coins": 100, "rep": 160,
                "explanation": (
                    "Правильно — авиаперевозок у Сбера нет. "
                    "Зато есть: GigaChat, СберЗдоровье, СберМаркет, Окко, 2ГИС и многое другое."
                ),
            },
            {
                "id": "sber_q6",
                "title": "Акционеры Сбера",
                "story": (
                    "На стенде 'Структура собственности' ты видишь круговую диаграмму. "
                    "Самый большой сектор — государство..."
                ),
                "question": "Кто является крупнейшим акционером Сбербанка?",
                "options": [
                    "Министерство финансов России (напрямую)",
                    "Банк России (~50% + 1 акция)",
                    "ВТБ (перекрёстное владение)",
                    "ПАО Газпром (стратегический партнёр)",
                ],
                "correct": 1,
                "xp": 130, "coins": 90, "rep": 140,
                "explanation": (
                    "Правильно! Контрольный пакет (~50%+1 акция) принадлежит "
                    "Центральному банку России. Остальные акции торгуются на MOEX "
                    "и принадлежат частным и иностранным инвесторам."
                ),
            },
            {
                "id": "sber_q7",
                "title": "Мультипликатор P/E",
                "story": (
                    "Молодой аналитик объясняет тебе базовые мультипликаторы оценки акций. "
                    "Первый в списке — P/E..."
                ),
                "question": "Что означает мультипликатор P/E = 5 у акции Сбербанка?",
                "options": [
                    "При текущей прибыли компания 'окупится' за 5 лет",
                    "Дивиденд составляет 5% от цены акции",
                    "Акция стоит в 5 раз дороже балансовой стоимости",
                    "Прибыль за год выросла в 5 раз",
                ],
                "correct": 0,
                "xp": 160, "coins": 110, "rep": 160,
                "explanation": (
                    "Верно! P/E = цена акции / прибыль на акцию. "
                    "P/E = 5: при текущей прибыли компания окупится за 5 лет. "
                    "У Сбера в 2024 году P/E был около 4-5 — ниже среднего по развитым рынкам."
                ),
            },
            {
                "id": "sber_q8",
                "title": "ИИС — налоговый лайфхак",
                "story": (
                    "Клиент хочет вложить деньги в акции. "
                    "Ты рассказываешь ему об умном способе инвестировать..."
                ),
                "question": "Какой главный бонус даёт ИИС тип А?",
                "options": [
                    "Освобождение от налога на дивиденды навсегда",
                    "Налоговый вычет 13% от внесённой суммы (до 52 000 руб./год)",
                    "Возврат 20% от всей суммы инвестиций сразу",
                    "Двойная ставка дивидендов по сравнению с обычным счётом",
                ],
                "correct": 1,
                "xp": 170, "coins": 120, "rep": 170,
                "explanation": (
                    "Правильно! ИИС тип А даёт вычет 13% с суммы взноса до 400 000 руб./год. "
                    "Максимальный возврат — 52 000 рублей в год. "
                    "Фактически гарантированная доходность 13% на вложенные средства."
                ),
            },
            {
                "id": "sber_q9",
                "title": "Рыночная капитализация",
                "story": (
                    "Новостная лента: 'Капитализация Сбербанка впервые превысила 6 трлн рублей'. "
                    "Коллега спрашивает: а как это вообще считается?"
                ),
                "question": "Как рассчитывается рыночная капитализация компании?",
                "options": [
                    "Сумма всех активов минус долги",
                    "Годовая выручка умножить на 10",
                    "Количество акций × текущая цена одной акции",
                    "Суммарная прибыль за последние 5 лет",
                ],
                "correct": 2,
                "xp": 140, "coins": 95, "rep": 150,
                "explanation": (
                    "Верно! Капитализация = количество акций в обращении × цена одной акции. "
                    "Например: 22 млрд акций × 280 рублей ≈ 6,2 трлн рублей. "
                    "Это рыночная оценка всей компании инвесторами в реальном времени."
                ),
            },
            {
                "id": "sber_q10",
                "title": "Buyback — обратный выкуп",
                "story": (
                    "На конференции Сбер объявляет программу buyback. "
                    "Акции сразу растут на 3%. Инвестор рядом радуется — но почему?"
                ),
                "question": "Почему buyback обычно позитивен для акционеров?",
                "options": [
                    "Компания возвращает деньги акционерам напрямую на счёт",
                    "Снижается число акций в обращении — доля каждого акционера и EPS растут",
                    "После buyback акции обязательно растут в 2 раза",
                    "Государство освобождает компанию от налогов на 3 года",
                ],
                "correct": 1,
                "xp": 190, "coins": 130, "rep": 190,
                "explanation": (
                    "Правильно! При buyback компания скупает собственные акции с рынка, "
                    "уменьшая их количество. Это увеличивает EPS и долю каждого акционера. "
                    "Аналог дивиденда, но без немедленного налога."
                ),
            },
            {
                "id": "sber_q11",
                "title": "СберИнвестиции",
                "story": (
                    "Клиент хочет купить акции прямо через мобильное приложение. "
                    "Ты объясняешь, как это сделать..."
                ),
                "question": "Через какой сервис Сбербанк предлагает клиентам инвестировать в акции?",
                "options": [
                    "СберБизнес (для юридических лиц)",
                    "СберИнвестиции (в приложении СберБанк Онлайн)",
                    "СберФакторинг (финансирование под поставки)",
                    "СберЛизинг (аренда оборудования)",
                ],
                "correct": 1,
                "xp": 120, "coins": 80, "rep": 130,
                "explanation": (
                    "Верно! СберИнвестиции — брокерский сервис внутри СберБанк Онлайн. "
                    "Клиент открывает брокерский счёт или ИИС и покупает акции, облигации, ETF. "
                    "Один из крупнейших розничных брокеров России."
                ),
            },
            {
                "id": "sber_q12",
                "title": "Дивидендная доходность",
                "story": (
                    "Клиент: 'Сколько я заработаю на дивидендах, если куплю "
                    "акции Сбера по 280 рублей, а дивиденд — 33 рубля?'"
                ),
                "question": "Чему равна дивидендная доходность акции при цене 280 руб. и дивиденде 33 руб.?",
                "options": [
                    "280 ÷ 33 ≈ 8,5%",
                    "33 ÷ 280 × 100% ≈ 11,8%",
                    "(280 − 33) ÷ 280 × 100% ≈ 88,2%",
                    "33 × 280 = 9 240 рублей",
                ],
                "correct": 1,
                "xp": 180, "coins": 120, "rep": 175,
                "explanation": (
                    "Правильно! Дивидендная доходность = дивиденд / цена × 100%. "
                    "33 ÷ 280 × 100% ≈ 11,8%. "
                    "Это как депозит под 11,8% годовых (без учёта изменения цены акции)."
                ),
            },
            {
                "id": "sber_q13",
                "title": "Привилегированные акции",
                "story": (
                    "На торгах MOEX ты видишь две позиции: SBER и SBERP. "
                    "Клиент спрашивает в чём разница..."
                ),
                "question": "Чем привилегированные акции (преф.) отличаются от обыкновенных?",
                "options": [
                    "Преф. даёт право голоса, обычные — нет",
                    "Преф. имеет приоритет на дивиденды, но обычно без права голоса",
                    "Преф. торгуется только на внебиржевом рынке",
                    "Преф. выпускается только государственными банками",
                ],
                "correct": 1,
                "xp": 150, "coins": 100, "rep": 155,
                "explanation": (
                    "Верно! Привилегированные акции (SBERP) гарантируют приоритетный дивиденд, "
                    "но обычно без права голоса. У Сбера SBERP часто торгуется с небольшим дисконтом к SBER."
                ),
            },
            {
                "id": "sber_q14",
                "title": "ROE — рентабельность капитала",
                "story": (
                    "В аналитическом отчёте читаешь: 'ROE Сбербанка в 2023 году — 25%. "
                    "Один из лучших показателей среди мировых банков.' "
                    "Что это означает для инвестора?"
                ),
                "question": "Что такое ROE (Return on Equity)?",
                "options": [
                    "Процент акций в свободном обращении",
                    "Отношение чистой прибыли к собственному капиталу — рентабельность",
                    "Рост выручки за последний год",
                    "Размер резервного фонда на случай кризиса",
                ],
                "correct": 1,
                "xp": 200, "coins": 140, "rep": 200,
                "explanation": (
                    "Правильно! ROE = Чистая прибыль / Собственный капитал × 100%. "
                    "ROE 25%: на каждый рубль капитала Сбер зарабатывает 25 копеек прибыли. "
                    "Средний ROE банков в мире — 10-12%. Высокий ROE говорит об эффективности."
                ),
            },
            {
                "id": "sber_q15",
                "title": "P/BV и недооценённость",
                "story": (
                    "Опытный инвестор: 'Сбер стоит дешевле своих активов — P/BV ниже 1! "
                    "Это редкость для такого качественного банка.'"
                ),
                "question": "Что означает P/BV (цена/балансовая стоимость) < 1?",
                "options": [
                    "Акция переоценена — инвесторы ждут падения",
                    "Рынок оценивает компанию дешевле её балансовых активов — потенциальная недооценка",
                    "Компания убыточна и её активы обесценились",
                    "Дивидендная доходность выше ставки ЦБ",
                ],
                "correct": 1,
                "xp": 220, "coins": 150, "rep": 210,
                "explanation": (
                    "Верно! P/BV < 1: компанию можно купить 'дешевле активов' — "
                    "как будто покупаешь рубль за 80 копеек. "
                    "Для банка с высоким ROE это часто сигнализирует о недооценённости."
                ),
            },
        ],
    },
    "lukoil": {
        "name": "ЛУКОЙЛ-НАФТАГРАД",
        "emoji": "🛢️",
        "sector": "Нефть и газ",
        "description": (
            "Вторая по размеру частная нефтяная компания в мире после ExxonMobil.\n"
            "Обеспечивает <b>2,2% мировой добычи нефти</b>.\n"
            "Один из лидеров по дивидендной доходности на MOEX."
        ),
        "income_per_hour": 15,
        "rep_rank": ["Новичок", "Знакомый", "Доверенный", "Партнёр", "Легенда"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 1,
        "quests": [
            {
                "id": "lukoil_q1",
                "title": "Место в мире",
                "story": (
                    "На входе в ЛУКОЙЛ-НАФТАГРАД висит огромная карта мира "
                    "с флажками во всех странах присутствия. Охранник задаёт вопрос..."
                ),
                "question": "Какое место занимает ЛУКОЙЛ среди мировых частных нефтяных компаний по запасам?",
                "options": ["Первое", "Второе", "Пятое", "Десятое"],
                "correct": 1,
                "xp": 120, "coins": 90, "rep": 150,
                "explanation": (
                    "Верно — второе место! ЛУКОЙЛ уступает только ExxonMobil "
                    "среди частных нефтяных компаний по доказанным запасам углеводородов."
                ),
            },
            {
                "id": "lukoil_q2",
                "title": "Вертикальная интеграция",
                "story": (
                    "Аналитик объясняет бизнес-модель ЛУКОЙЛа. "
                    "Он использует термин, который часто звучит в описании крупных нефтяников..."
                ),
                "question": "Что означает 'вертикально интегрированная нефтяная компания'?",
                "options": [
                    "Компания работает только в вертикальных скважинах",
                    "Компания охватывает всю цепочку: добыча → переработка → продажа",
                    "Компания управляется по вертикали власти",
                    "Компания экспортирует нефть только трубопроводом",
                ],
                "correct": 1,
                "xp": 160, "coins": 100, "rep": 160,
                "explanation": (
                    "Правильно! Вертикальная интеграция: разведка и добыча → НПЗ → "
                    "транспортировка → АЗС. Это снижает зависимость от внешних поставщиков и повышает маржу."
                ),
            },
            {
                "id": "lukoil_q3",
                "title": "Нефть падает",
                "story": (
                    "Срочное сообщение: нефть марки Brent упала на 15% за 3 дня. "
                    "Акции ЛУКОЙЛа снизились на 10%. Клиент в панике..."
                ),
                "question": "Что наиболее вероятно вызвало резкое падение нефти?",
                "options": [
                    "Обнаружение огромных новых запасов нефти",
                    "Замедление мировой экономики + рост добычи ОПЕК",
                    "Закрытие всех НПЗ в Европе",
                    "Курс рубля резко укрепился",
                ],
                "correct": 1,
                "xp": 200, "coins": 140, "rep": 200,
                "explanation": (
                    "Верно! Нефть падает при снижении спроса (замедление экономики Китая) "
                    "и росте предложения (увеличение квот ОПЕК+). "
                    "Именно такая комбинация создаёт максимальное давление на цену."
                ),
            },
            {
                "id": "lukoil_q4",
                "title": "Независимость",
                "story": (
                    "На совещании аналитиков обсуждают уникальность ЛУКОЙЛа "
                    "среди российских нефтяных компаний..."
                ),
                "question": "Чем ЛУКОЙЛ принципиально отличается от Роснефти и Газпрома?",
                "options": [
                    "Добывает больше нефти",
                    "Является частной компанией без государственного участия",
                    "Работает только в России",
                    "Не платит налоги",
                ],
                "correct": 1,
                "xp": 140, "coins": 90, "rep": 150,
                "explanation": (
                    "Правильно! ЛУКОЙЛ — единственная крупная российская нефтяная компания, "
                    "полностью свободная от государственного участия. "
                    "Роснефть и Газпром контролируются государством."
                ),
            },
            {
                "id": "lukoil_q5",
                "title": "Дивидендная история",
                "story": (
                    "Ты изучаешь историческую таблицу дивидендов ЛУКОЙЛа. "
                    "Компания известна дивидендной дисциплиной даже в кризисные годы..."
                ),
                "question": "Какова дивидендная политика ЛУКОЙЛа?",
                "options": [
                    "Платить дивиденды только в прибыльные годы",
                    "Направлять не менее 100% скорректированного FCF на дивиденды",
                    "Фиксированный дивиденд 10 рублей в год",
                    "Дивиденды платятся раз в 5 лет",
                ],
                "correct": 1,
                "xp": 180, "coins": 130, "rep": 180,
                "explanation": (
                    "Верно! ЛУКОЙЛ обязался направлять на дивиденды не менее 100% FCF. "
                    "Это делает его одной из самых щедрых дивидендных компаний MOEX. "
                    "Дивиденды выплачиваются дважды в год."
                ),
            },
            {
                "id": "lukoil_q6",
                "title": "Нефть Urals vs Brent",
                "story": (
                    "На торговом терминале ты видишь: Brent — $85, Urals — $77. "
                    "Клиент спрашивает: почему разница?"
                ),
                "question": "Почему российская нефть Urals торгуется дешевле эталона Brent?",
                "options": [
                    "Urals — тяжёлая нефть с повышенным содержанием серы",
                    "Urals добывается в труднодоступных районах — дороже логистика",
                    "Россия намеренно занижает цену для привлечения покупателей",
                    "Это политическое решение ОПЕК+",
                ],
                "correct": 0,
                "xp": 150, "coins": 100, "rep": 155,
                "explanation": (
                    "Правильно! Urals — 'тяжёлая сернистая' нефть. "
                    "Brent и WTI — 'лёгкие сладкие' (низкосернистые) марки, "
                    "из которых проще производить нефтепродукты. "
                    "Поэтому Urals продаётся с дисконтом к Brent (~5-15 USD/барр.)."
                ),
            },
            {
                "id": "lukoil_q7",
                "title": "Сколько литров в барреле?",
                "story": (
                    "На переговорах о поставках трейдер спрашивает: "
                    "'Вы знаете, сколько литров вы получите за каждый баррель в контракте?'"
                ),
                "question": "Сколько литров содержится в одном барреле нефти?",
                "options": ["100 литров", "159 литров", "200 литров", "42 литра"],
                "correct": 1,
                "xp": 100, "coins": 70, "rep": 110,
                "explanation": (
                    "Правильно — 158,987 литров, принято округлять до 159 л. "
                    "Баррель — американская единица объёма. "
                    "Цена барреля Brent в долларах — международный стандарт нефтяных торгов."
                ),
            },
            {
                "id": "lukoil_q8",
                "title": "ОПЕК+ и Россия",
                "story": (
                    "Новость: 'ОПЕК+ договорился о сокращении добычи на 1 млн баррелей/сутки'. "
                    "Акции ЛУКОЙЛа растут. Коллега: почему?"
                ),
                "question": "Что такое ОПЕК+ и почему его решения влияют на ЛУКОЙЛ?",
                "options": [
                    "Европейский нефтяной регулятор — устанавливает стандарты добычи",
                    "Картель нефтедобывающих стран, куда входит Россия — координирует объёмы добычи",
                    "Биржа нефтяных фьючерсов в Дубае",
                    "Организация по защите экологии нефтяных регионов",
                ],
                "correct": 1,
                "xp": 160, "coins": 110, "rep": 165,
                "explanation": (
                    "Верно! ОПЕК+ — расширенный картель (ОПЕК + Россия и другие). "
                    "Сокращение добычи → меньше предложения → цена нефти растёт → "
                    "выручка ЛУКОЙЛа растёт → акции дорожают."
                ),
            },
            {
                "id": "lukoil_q9",
                "title": "FCF — что остаётся?",
                "story": (
                    "Финдиректор ЛУКОЙЛа: 'В 2023 году мы направили 100% FCF на дивиденды.' "
                    "Инвестор: 'Это фантастика!' Но что такое FCF?"
                ),
                "question": "Что такое FCF (свободный денежный поток)?",
                "options": [
                    "Валовая выручка от продажи нефти до налогов",
                    "Денежные средства после операционных расходов и капитальных вложений",
                    "Резервный фонд на случай кризиса",
                    "Чистая прибыль по МСФО",
                ],
                "correct": 1,
                "xp": 200, "coins": 135, "rep": 195,
                "explanation": (
                    "Правильно! FCF = операционный денежный поток − капитальные затраты. "
                    "Это 'реальные' деньги, остающиеся после всех необходимых трат. "
                    "Именно FCF используется для дивидендов, buyback или погашения долгов."
                ),
            },
            {
                "id": "lukoil_q10",
                "title": "Нефть и рубль",
                "story": (
                    "Нефть Brent резко выросла с $70 до $90. "
                    "Коллега: 'Рубль сейчас укрепится!' "
                    "Но почему эта связь существует?"
                ),
                "question": "Почему рост нефтяных цен обычно укрепляет рубль?",
                "options": [
                    "ЦБ автоматически повышает ставку при дорогой нефти",
                    "Нефтяная выручка — крупнейший источник валютных поступлений в Россию",
                    "ОПЕК+ запрещает покупать рубли при дешёвой нефти",
                    "Зависимости нет — рубль определяется только ставкой ЦБ",
                ],
                "correct": 1,
                "xp": 170, "coins": 115, "rep": 170,
                "explanation": (
                    "Верно! Нефтяная выручка приходит в долларах → нефтяники конвертируют в рубли → "
                    "спрос на рубли растёт → рубль укрепляется. "
                    "Нефть — ~40-50% российского экспорта."
                ),
            },
            {
                "id": "lukoil_q11",
                "title": "Нефтепереработка",
                "story": (
                    "На экскурсии по НПЗ ЛУКОЙЛа: "
                    "'Это сердце завода — установка каталитического крекинга. "
                    "Здесь сырая нефть превращается в ценные продукты.'"
                ),
                "question": "Что такое крекинг нефти?",
                "options": [
                    "Поиск трещин в трубопроводах с помощью ультразвука",
                    "Расщепление тяжёлых нефтяных фракций на более лёгкие при высокой температуре",
                    "Смешивание нефти разных марок для стабилизации качества",
                    "Закачка воды в нефтяной пласт для повышения давления",
                ],
                "correct": 1,
                "xp": 180, "coins": 120, "rep": 180,
                "explanation": (
                    "Правильно! Крекинг (от crack — раскалывать) — термохимическое разложение "
                    "тяжёлых фракций. Из мазута получают бензин, дизель, керосин и газ. "
                    "Собственные НПЗ ЛУКОЙЛа — ключевое преимущество вертикальной интеграции."
                ),
            },
            {
                "id": "lukoil_q12",
                "title": "Сеть АЗС",
                "story": (
                    "Едешь по трассе и видишь знакомый красно-белый логотип. "
                    "ЛУКОЙЛ — один из крупнейших операторов АЗС в России и Европе."
                ),
                "question": "Под каким брендом ЛУКОЙЛ развивает сеть заправочных станций?",
                "options": [
                    "Под собственным брендом ЛУКОЙЛ — крупнейшая частная сеть АЗС в России",
                    "ТНК-АЗС (бренд после поглощения ТНК-BP)",
                    "Газпромнефть (партнёрское соглашение)",
                    "EkoNiva (европейское подразделение)",
                ],
                "correct": 0,
                "xp": 110, "coins": 75, "rep": 120,
                "explanation": (
                    "Верно! ЛУКОЙЛ использует собственный бренд. "
                    "~2 800 АЗС в России и ~1 000 в Европе. "
                    "Это часть вертикальной интеграции: добыча → переработка → продажа топлива клиентам."
                ),
            },
            {
                "id": "lukoil_q13",
                "title": "Санкции 2022",
                "story": (
                    "Февраль 2022. Санкции. Европейские НПЗ ЛУКОЙЛа заморожены. "
                    "Однако через год акции снова торгуются уверенно..."
                ),
                "question": "Как ЛУКОЙЛ адаптировался к санкциям 2022 года?",
                "options": [
                    "Прекратил добычу нефти на период санкций",
                    "Переориентировал экспорт с Европы на Азию и продал европейские НПЗ",
                    "Национализировался и перешёл под контроль государства",
                    "Объединился с Роснефтью для совместного противодействия",
                ],
                "correct": 1,
                "xp": 190, "coins": 130, "rep": 190,
                "explanation": (
                    "Правильно! ЛУКОЙЛ как частная компания проявил гибкость: "
                    "перенаправил потоки нефти в Индию и Китай, "
                    "договорился о продаже европейских НПЗ. "
                    "Несмотря на трудности, компания сохранила прибыльность."
                ),
            },
            {
                "id": "lukoil_q14",
                "title": "Доказанные запасы",
                "story": (
                    "Аналитик: 'Главное богатство нефтяной компании — не заводы, "
                    "а доказанные запасы.' Новый сотрудник спрашивает: что это?"
                ),
                "question": "Что такое 'доказанные запасы' нефти (proved reserves)?",
                "options": [
                    "Вся нефть, которая когда-либо находилась в недрах региона",
                    "Запасы, уже добытые и поступившие в трубопровод",
                    "Запасы, рентабельные к извлечению при текущих ценах и технологиях",
                    "Стратегический резерв, замороженный государством",
                ],
                "correct": 2,
                "xp": 170, "coins": 115, "rep": 175,
                "explanation": (
                    "Верно! Доказанные запасы (1P) — объём нефти и газа, "
                    "рентабельный при текущих ценах, технологиях и законодательстве. "
                    "ЛУКОЙЛ — #2 среди частных компаний мира по этому показателю."
                ),
            },
            {
                "id": "lukoil_q15",
                "title": "Нефтегаз в индексе Мосбиржи",
                "story": (
                    "Клиент купил ETF на индекс Мосбиржи и удивляется: "
                    "'Почему, когда нефть растёт, мой фонд тоже растёт, "
                    "даже если там не только нефтяные акции?'"
                ),
                "question": "Почему нефтяные акции так сильно влияют на индекс Мосбиржи?",
                "options": [
                    "Нефтяные акции не влияют — индекс отражает всю экономику равномерно",
                    "Нефтегазовый сектор занимает около 40-45% индекса Мосбиржи по капитализации",
                    "Только Газпром входит в индекс от нефтяного сектора",
                    "Нефть влияет только через курс доллара",
                ],
                "correct": 1,
                "xp": 200, "coins": 140, "rep": 200,
                "explanation": (
                    "Правильно! Нефтегаз (ЛУКОЙЛ, Роснефть, Газпром, Новатэк) "
                    "занимает ~40-45% веса в индексе Мосбиржи. "
                    "Рост нефтяных цен тянет весь российский рынок вверх — "
                    "один из самых нефтезависимых индексов в мире."
                ),
            },
        ],
    },
    "gazprom": {
        "name": "ГАЗПРОМ-ПЛАЗА",
        "emoji": "🔵",
        "sector": "Нефть и газ",
        "description": (
            "Крупнейшая в мире газодобывающая компания.\n"
            "Контролирует <b>~17% мировых запасов газа</b>.\n"
            "Государство владеет контрольным пакетом (~50,2%)."
        ),
        "income_per_hour": 12,
        "rep_rank": ["Новичок", "Знакомый", "Доверенный", "Партнёр", "Легенда"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 5,
        "quests": [
            {
                "id": "gazprom_q1", "title": "Рождение монополии",
                "story": "У входа в ГАЗПРОМ-ПЛАЗА — огромная стела с датой основания. Охранник, как обычно, задаёт вопрос...",
                "question": "В каком году Газпром был выделен в отдельную компанию?",
                "options": ["1965", "1989", "1993", "2001"],
                "correct": 1, "xp": 120, "coins": 90, "rep": 150,
                "explanation": "Правильно — 1989 год. Газпром создан на базе Министерства газовой промышленности СССР. В 1993 году преобразован в РАО 'Газпром', в 1998 — в ОАО.",
            },
            {
                "id": "gazprom_q2", "title": "Национальное достояние",
                "story": "На рекламном щите слоган: 'Газпром — национальное достояние России'. Клиент спрашивает, что это юридически означает...",
                "question": "Что означает статус 'национального достояния' для Газпрома с точки зрения акционерного контроля?",
                "options": [
                    "Компания полностью государственная и не торгуется на бирже",
                    "Государство контролирует более 50% акций — имеет право вето",
                    "Все дивиденды идут в государственный бюджет",
                    "Частным лицам запрещено владеть акциями",
                ],
                "correct": 1, "xp": 130, "coins": 85, "rep": 140,
                "explanation": "Верно! Государство (через Росимущество и структуры) контролирует ~50,2% Газпрома. Это даёт право вето на ключевые решения, но компания торгуется на MOEX и NYSE (АДР) — частные инвесторы владеют ~49,8%.",
            },
            {
                "id": "gazprom_q3", "title": "Монополия на экспорт",
                "story": "Аналитик объясняет, почему конкуренты Газпрома не могут сами продавать газ в Европу...",
                "question": "На что у Газпрома есть законодательная монополия в России?",
                "options": [
                    "На добычу природного газа внутри страны",
                    "На экспорт трубопроводного газа за рубеж",
                    "На строительство всех газопроводов",
                    "На установку цен на газ внутри России",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 160,
                "explanation": "Правильно! По закону 2006 года Газпром имеет монопольное право экспортировать газ по трубопроводам. НОВАТЭК и другие могут продавать СПГ (сжиженный газ) за рубеж, но трубопроводный экспорт — только Газпром.",
            },
            {
                "id": "gazprom_q4", "title": "Северный поток",
                "story": "На карте в переговорной комнате — трасса Северного потока по дну Балтийского моря. Клиент спрашивает, зачем он нужен...",
                "question": "Какова была главная цель строительства Северного потока?",
                "options": [
                    "Снабжать газом Скандинавию — ближайших соседей",
                    "Создать прямой маршрут в Германию, минуя транзитные страны (Украину, Польшу)",
                    "Уменьшить объёмы добычи за счёт более длинного пути",
                    "Получить доступ к шельфовым месторождениям в Балтике",
                ],
                "correct": 1, "xp": 170, "coins": 115, "rep": 170,
                "explanation": "Верно! Северный поток (запущен 2011) и Северный поток — 2 (построен, но не введён в коммерческую эксплуатацию) создавались для прямой поставки газа в Германию без зависимости от транзитных стран. В 2022 году оба трубопровода повреждены в результате диверсии.",
            },
            {
                "id": "gazprom_q5", "title": "Дивиденды 2022",
                "story": "Июнь 2022. Акционеры Газпрома проголосовали против выплаты рекордных дивидендов. Твои клиенты в шоке. Почему так произошло?",
                "question": "Почему акционеры Газпрома отказались от рекордных дивидендов летом 2022 года?",
                "options": [
                    "Компания получила убыток — денег не было",
                    "Государство изъяло дивиденды через повышение НДПИ, выплата акционерам стала нецелесообразной",
                    "Западные санкции заморозили все счета Газпрома",
                    "Технический сбой в реестре акционеров",
                ],
                "correct": 1, "xp": 200, "coins": 140, "rep": 200,
                "explanation": "Правильно! В 2022 году государство резко подняло НДПИ (налог на добычу) для Газпрома — фактически изъяло прибыль через налоги. После этого выплата дивидендов акционерам потеряла смысл. Акции упали на 30%+ за один день после объявления.",
            },
            {
                "id": "gazprom_q6", "title": "Сила Сибири",
                "story": "Новость: 'Сила Сибири' вышла на полную мощность. Акции Газпрома растут. Коллега спрашивает: куда и зачем идёт этот газопровод?",
                "question": "Куда поставляет газ трубопровод 'Сила Сибири'?",
                "options": ["В Японию через морской терминал", "В Китай по 30-летнему контракту", "В Индию через Среднюю Азию", "В Южную Корею через КНДР"],
                "correct": 1, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Верно! 'Сила Сибири' — газопровод из Якутии в Китай (запущен 2019). Контракт с CNPC на 30 лет, объём до 38 млрд куб.м/год. Для Газпрома это стратегический поворот на восток после потери европейского рынка.",
            },
            {
                "id": "gazprom_q7", "title": "Газпром Нефть",
                "story": "На экране торгового терминала рядом стоят два тикера: GAZP и SIBN. Клиент спрашивает — это одна компания?",
                "question": "Что такое Газпром Нефть (тикер SIBN) и как она связана с Газпромом?",
                "options": [
                    "Другое название той же компании",
                    "Дочерняя нефтяная компания Газпрома, отдельно торгуется на MOEX",
                    "Государственный нефтяной резерв",
                    "Совместное предприятие Газпрома и Роснефти",
                ],
                "correct": 1, "xp": 130, "coins": 85, "rep": 140,
                "explanation": "Правильно! Газпром Нефть — нефтедобывающая 'дочка' Газпрома (владеет ~96%). Отдельно торгуется на MOEX под тикером SIBN. По показателям эффективности часто превосходит материнскую компанию — акционеры иногда предпочитают её акции.",
            },
            {
                "id": "gazprom_q8", "title": "Дисконт к Лукойлу",
                "story": "Аналитик показывает таблицу: P/E Газпрома — 3, P/E Лукойла — 5. Газпром выглядит дешевле, но инвесторы всё равно выбирают Лукойл...",
                "question": "Почему Газпром исторически торгуется с дисконтом к Лукойлу по мультипликаторам?",
                "options": [
                    "Газпром добывает меньше нефти и газа",
                    "Риски корпоративного управления: непредсказуемые дивиденды, расходы на политические проекты",
                    "Газпром не платит дивиденды в принципе",
                    "Акции Газпрома торгуются только в России",
                ],
                "correct": 1, "xp": 190, "coins": 130, "rep": 185,
                "explanation": "Верно! Инвесторы дисконтируют Газпром за риски госуправления: огромная инвестпрограмма (Северный поток, Сила Сибири) с сомнительной доходностью, непредсказуемые дивиденды, политические решения. Лукойл — частная компания с дисциплинированным менеджментом, платит 100% FCF.",
            },
            {
                "id": "gazprom_q9", "title": "Турецкий поток",
                "story": "2022 год. Европейские маршруты заблокированы. На карте появляется новый маршрут через Турцию...",
                "question": "Зачем построен 'Турецкий поток'?",
                "options": [
                    "Для поставок газа в Турцию — она крупнейший потребитель",
                    "Маршрут в Южную Европу через Турцию, обходящий Украину и Польшу",
                    "Альтернатива Северному потоку для поставок в Германию",
                    "Транзит иранского газа через Россию в Европу",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Правильно! Турецкий поток (2020) подаёт газ в Турцию и далее — в Болгарию, Сербию, Венгрию. Это альтернативный маршрут, не зависящий от украинской ГТС. Турция получила статус газового хаба для Южной Европы.",
            },
            {
                "id": "gazprom_q10", "title": "Газовый хаб TTF",
                "story": "В торговом терминале ты видишь цену: TTF — €45/МВтч. Это ориентир для всего европейского рынка газа...",
                "question": "Что такое TTF (Title Transfer Facility)?",
                "options": [
                    "Российский газовый хаб в Тюмени",
                    "Нидерландский виртуальный хаб — главный европейский бенчмарк цен на газ",
                    "Формула расчёта тарифов на транзит газа через Украину",
                    "Налог на передачу газа (Transfer Tax Fee)",
                ],
                "correct": 1, "xp": 170, "coins": 115, "rep": 170,
                "explanation": "Верно! TTF — нидерландская виртуальная торговая точка, где определяется 'спотовая' цена газа в Европе. Контракты Газпрома с европейскими покупателями часто привязаны к TTF. Рекорд TTF: €345/МВтч в августе 2022 — в 10 раз выше нормы.",
            },
            {
                "id": "gazprom_q11", "title": "Санкции и экспорт",
                "story": "2021 год: Газпром поставил в Европу 185 млрд куб.м газа — рекорд. 2023 год: совсем другая картина...",
                "question": "Как изменился экспорт Газпрома в Европу после 2022 года?",
                "options": [
                    "Вырос — Европа стала зависеть от газа больше",
                    "Упал с ~185 до ~25-28 млрд куб.м — потеря ~85% европейских объёмов",
                    "Остался прежним — санкции не затронули газ",
                    "Снизился на 20% — часть объёмов перенаправили в Китай",
                ],
                "correct": 1, "xp": 200, "coins": 140, "rep": 200,
                "explanation": "Правильно! Европа резко сократила зависимость от российского газа: построила СПГ-терминалы, переключилась на норвежский и американский СПГ. Экспорт Газпрома в Европу упал в ~7 раз. Это крупнейший структурный удар по бизнесу компании.",
            },
            {
                "id": "gazprom_q12", "title": "EBITDA компании",
                "story": "В аналитическом отчёте: 'EBITDA Газпрома за 2023 — 2,8 трлн рублей'. Клиент спрашивает что это такое...",
                "question": "Что такое EBITDA и почему эта метрика важна для оценки Газпрома?",
                "options": [
                    "Сумма всех долгов компании",
                    "Прибыль до вычета процентов, налогов и амортизации — показатель операционной эффективности",
                    "Объём добытого газа в денежном выражении",
                    "Рыночная капитализация минус долг",
                ],
                "correct": 1, "xp": 155, "coins": 105, "rep": 160,
                "explanation": "Верно! EBITDA позволяет сравнивать компании из разных стран и налоговых режимов. Мультипликатор EV/EBITDA (стоимость компании / EBITDA) — один из ключевых для нефтегаза. Низкий EV/EBITDA при высокой EBITDA может сигнализировать о недооценённости.",
            },
            {
                "id": "gazprom_q13", "title": "Газпромбанк",
                "story": "Клиент говорит: 'Я хочу открыть счёт в Газпромбанке — он же часть Газпрома?' Ты уточняешь...",
                "question": "Как связан Газпромбанк с ПАО Газпром?",
                "options": [
                    "Это одна и та же компания — просто разные отделы",
                    "Газпромбанк — дочерний банк, контролируемый Газпромом, обслуживает корпоративных клиентов",
                    "Газпромбанк основан государством независимо от Газпрома",
                    "Газпром купил банк у иностранных инвесторов в 2022 году",
                ],
                "correct": 1, "xp": 120, "coins": 80, "rep": 130,
                "explanation": "Правильно! Газпромбанк — один из крупнейших банков России, фактически принадлежит структурам Газпрома. Обслуживает газовую отрасль, но работает и с физическими лицами. После 2022 года попал под санкции ЕС и США.",
            },
            {
                "id": "gazprom_q14", "title": "Долговая нагрузка",
                "story": "В презентации для инвесторов: 'Net Debt/EBITDA Газпрома — 2,8x'. Это критично?",
                "question": "Что показывает мультипликатор Net Debt/EBITDA?",
                "options": [
                    "Долю государства в акционерном капитале",
                    "Сколько лет потребуется компании при текущей EBITDA чтобы погасить весь чистый долг",
                    "Соотношение долга к рыночной капитализации",
                    "Процентную ставку по кредитам компании",
                ],
                "correct": 1, "xp": 180, "coins": 120, "rep": 180,
                "explanation": "Верно! Net Debt/EBITDA = 2,8x означает: при текущей прибыли долг можно погасить за ~2,8 года. Норма для нефтегаза — до 2x. Высокая нагрузка ограничивает дивиденды и инвестиции. У Лукойла этот показатель близок к нулю — нет долга.",
            },
            {
                "id": "gazprom_q15", "title": "Голубое топливо",
                "story": "На экскурсии для школьников экскурсовод объясняет почему газ называют 'голубым топливом'. Клиент рядом тоже не знает ответа...",
                "question": "Почему природный газ называют 'голубым топливом'?",
                "options": [
                    "Газ окрашивают в синий цвет для безопасности на заводах",
                    "При сжигании метан даёт голубоватое пламя; газ чище угля и нефти экологически",
                    "Трубопроводы традиционно красят в голубой цвет",
                    "Газ хранится в голубых цистернах по стандарту ООН",
                ],
                "correct": 1, "xp": 110, "coins": 75, "rep": 120,
                "explanation": "Правильно! Метан горит голубоватым пламенем. 'Голубое топливо' — также маркетинговый термин, подчёркивающий экологическое превосходство газа: при сжигании выделяет меньше CO₂, чем уголь (~45%) и нефть (~25%).",
            },
        ],
    },
    "yandex": {
        "name": "ЯНДЕКС-КАМПУС",
        "emoji": "🟡",
        "sector": "Технологии",
        "description": (
            "Крупнейшая технологическая компания России.\n"
            "Доля в поиске: <b>~63%</b> российского рынка.\n"
            "В 2024 году прошла реструктуризацию — российский бизнес выкупили менеджеры."
        ),
        "income_per_hour": 20,
        "rep_rank": ["Новичок", "Знакомый", "Доверенный", "Партнёр", "Легенда"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 8,
        "quests": [
            {
                "id": "yandex_q1", "title": "Рождение поисковика",
                "story": "В холле ЯНДЕКС-КАМПУСА — стенд с историей компании. Первая строка: 'Основан в 1997 году...' Охранник задаёт традиционный вопрос.",
                "question": "Кто основал Яндекс и в каком году?",
                "options": [
                    "Павел Дуров, 2006 год",
                    "Аркадий Волож и Илья Сегалович, 1997 год",
                    "Михаил Фридман, 2000 год",
                    "Герман Греф, 2010 год",
                ],
                "correct": 1, "xp": 120, "coins": 85, "rep": 140,
                "explanation": "Правильно! Аркадий Волож и Илья Сегалович основали Яндекс в 1997 году. Название образовано от 'Я' (первая буква русского алфавита) + 'ndex' (от index). Сегалович придумал само слово 'Яндекс'.",
            },
            {
                "id": "yandex_q2", "title": "Царь поиска",
                "story": "В переговорной комнате — диаграмма рынка поиска в России. Жёлтый сектор явно доминирует...",
                "question": "Какую долю рынка поиска в России занимает Яндекс?",
                "options": ["~35%", "~50%", "~63%", "~85%"],
                "correct": 2, "xp": 130, "coins": 90, "rep": 145,
                "explanation": "Верно! Яндекс занимает ~63% рынка поиска в России (Google — ~29%). Это уникальная ситуация: одна из немногих стран, где Google не является лидером. Причина — Яндекс лучше понимает русский язык и локальный контент.",
            },
            {
                "id": "yandex_q3", "title": "IPO на NASDAQ",
                "story": "В музее компании — копия газеты Wall Street Journal от 2011 года: 'Яндекс провёл крупнейшее IPO Рунета на NASDAQ'...",
                "question": "Когда и на какой бирже прошло историческое IPO Яндекса?",
                "options": [
                    "2008 год, Московская биржа",
                    "2011 год, NASDAQ (США)",
                    "2015 год, Лондонская биржа",
                    "2020 год, NYSE (США)",
                ],
                "correct": 1, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Правильно! В мае 2011 года Яндекс вышел на NASDAQ, привлёк $1,3 млрд. Это было второе по величине IPO интернет-компании в США после Google (2004). Акции в первый день выросли на 55%.",
            },
            {
                "id": "yandex_q4", "title": "Откуда деньги",
                "story": "Финансовый директор рассказывает: '65% нашей выручки — один бизнес.' Какой?",
                "question": "Какой источник приносит основную часть выручки Яндекса?",
                "options": [
                    "Яндекс Такси — самый большой сервис по пользователям",
                    "Контекстная реклама (Яндекс Директ) в поиске и на сайтах-партнёрах",
                    "Подписка Яндекс Плюс",
                    "Облачные услуги Yandex Cloud",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Верно! Контекстная реклама — ~65% выручки Яндекса. Рекламодатели платят за клики по объявлениям в поиске и на сайтах рекламной сети. Это та же бизнес-модель что у Google — поиск генерирует данные о намерениях пользователя, реклама монетизирует эти данные.",
            },
            {
                "id": "yandex_q5", "title": "Алиса везде",
                "story": "Ты спрашиваешь у умной колонки на стенде: 'Алиса, как дела?' Голосовой ИИ Яндекса отвечает...",
                "question": "Что такое Алиса в экосистеме Яндекса?",
                "options": [
                    "Чат-бот для клиентской поддержки",
                    "Голосовой ИИ-ассистент, встроенный в устройства, автомобили и приложения",
                    "Система умного дома только для Яндекс Станции",
                    "Искусственный интеллект для рекламных алгоритмов",
                ],
                "correct": 1, "xp": 120, "coins": 80, "rep": 130,
                "explanation": "Правильно! Алиса — голосовой ИИ-ассистент Яндекса (запущен 2017). Работает в Яндекс Станции, смартфонах, автомобилях с Яндекс.Авто, на умных телевизорах. Основана на YandexGPT, постоянно обновляется.",
            },
            {
                "id": "yandex_q6", "title": "Реструктуризация 2024",
                "story": "Новость 2024 года: 'Яндекс завершил разделение бизнеса'. Одни акции делистингованы, появились новые. Что произошло?",
                "question": "Что произошло с Яндексом в ходе реструктуризации 2024 года?",
                "options": [
                    "Яндекс слился с VK (ВКонтакте)",
                    "Российский бизнес выкупила группа менеджеров; зарубежные активы остались у Yandex N.V. в Нидерландах",
                    "Государство национализировало Яндекс",
                    "Яндекс провёл SPO и привлёк новых иностранных инвесторов",
                ],
                "correct": 1, "xp": 200, "coins": 140, "rep": 200,
                "explanation": "Правильно! В 2024 году российский Яндекс выкупили российские менеджеры и ЗПИФ Аргонавт. Голландская Yandex N.V. переименована в Nebius и сохранила зарубежные AI-активы. Акции YDEX на MOEX — это уже новая российская компания.",
            },
            {
                "id": "yandex_q7", "title": "P/E технологий",
                "story": "Аналитик: 'P/E Яндекса — 30, P/E Сбера — 5. Яндекс переоценён?' Клиент ждёт ответа...",
                "question": "Почему технологические компании торгуются с высоким P/E по сравнению с банками и нефтяниками?",
                "options": [
                    "Инвесторы просто любят технологии — это мода",
                    "Рынок закладывает высокий рост прибыли в будущем: ждут что сегодняшний P/E станет низким",
                    "У технологических компаний нет долгов — поэтому дороже",
                    "Технологические акции менее рискованны и стоят premium за надёжность",
                ],
                "correct": 1, "xp": 180, "coins": 120, "rep": 180,
                "explanation": "Верно! Высокий P/E = высокие ожидания роста. Если инвестор ждёт что прибыль Яндекса удвоится за 3 года, сегодняшний P/E 30 превратится в P/E 15. Банки и нефтяники растут медленнее — поэтому их P/E ниже.",
            },
            {
                "id": "yandex_q8", "title": "Яндекс Go",
                "story": "На улице каждая вторая машина — с наклейкой такси Яндекс. Это не случайность...",
                "question": "Какую долю рынка такси в России занимает Яндекс Go (Такси)?",
                "options": ["~30%", "~50%", "Более 70%", "~90%"],
                "correct": 2, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Правильно! Яндекс Go доминирует с долей более 70% рынка агрегаторов такси в России. После ухода Uber (который продал долю Яндексу) конкуренция снизилась. Сервис также работает в СНГ, Африке, Европе.",
            },
            {
                "id": "yandex_q9", "title": "Битва маркетплейсов",
                "story": "Клиент: 'Я всегда покупал на Яндекс Маркете, но теперь вижу Wildberries и Ozon везде. Кто победит?'",
                "question": "Кто является главными конкурентами Яндекс Маркета на российском рынке e-commerce?",
                "options": [
                    "Amazon и AliExpress — международные гиганты",
                    "Wildberries и Ozon — отечественные маркетплейсы",
                    "Сбермегамаркет и Детский Мир",
                    "ВКонтакте и Telegram-магазины",
                ],
                "correct": 1, "xp": 130, "coins": 90, "rep": 140,
                "explanation": "Верно! Wildberries (~40% рынка) и Ozon (~25%) лидируют. Яндекс Маркет — третий (~10-12%). E-commerce в России растёт быстро, борьба идёт за логистику и ассортимент.",
            },
            {
                "id": "yandex_q10", "title": "Облако для бизнеса",
                "story": "ИТ-директор компании рассказывает: 'Мы перевели всю инфраструктуру в Yandex Cloud'. Что это значит?",
                "question": "Что предоставляет Yandex Cloud и почему это важный бизнес?",
                "options": [
                    "Хранение фотографий для физических лиц",
                    "Облачная инфраструктура для бизнеса: серверы, базы данных, ML — без покупки оборудования",
                    "Корпоративная почта и мессенджер",
                    "CDN для ускорения загрузки сайтов",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 155,
                "explanation": "Правильно! Yandex Cloud конкурирует с AWS, Azure, Google Cloud на российском рынке. Бизнесы арендуют вычислительные ресурсы, хранилища, ML-сервисы. После ухода западных облаков в 2022 году российский рынок открылся для Яндекса.",
            },
            {
                "id": "yandex_q11", "title": "YandexGPT",
                "story": "На конференции Яндекс демонстрирует YandexGPT — аналог ChatGPT. Клиент спрашивает: зачем, если уже есть ChatGPT?",
                "question": "В чём ключевое преимущество YandexGPT перед ChatGPT для российских пользователей?",
                "options": [
                    "YandexGPT работает без интернета, офлайн",
                    "Лучше знает русский язык, российский контекст и соответствует локальному законодательству",
                    "YandexGPT бесплатный, а ChatGPT — платный",
                    "YandexGPT быстрее отвечает на вопросы",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Верно! YandexGPT обучен на огромном корпусе русскоязычных текстов и лучше понимает российский контекст, сленг, юридические нормы. Также не блокируется в России в отличие от ChatGPT. Встроен в Алису и Яндекс Браузер.",
            },
            {
                "id": "yandex_q12", "title": "SEO vs реклама",
                "story": "Клиент платит за рекламу в Яндекс Директ. Коллега советует: 'Лучше вложи в SEO — органический трафик бесплатный.' Кто прав?",
                "question": "Чем SEO отличается от контекстной рекламы?",
                "options": [
                    "SEO — для мобильных устройств, реклама — для компьютеров",
                    "SEO даёт органические позиции бесплатно но долго; реклама — быстрый платный результат",
                    "SEO работает только в Яндексе, реклама — только в Google",
                    "SEO — тип таргетинга по интересам пользователя",
                ],
                "correct": 1, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Правильно! SEO (Search Engine Optimization) — работа над сайтом чтобы попасть в топ органической выдачи. Требует времени (3-12 месяцев) но трафик 'бесплатный'. Контекстная реклама (Директ) — мгновенный результат, но платишь за каждый клик.",
            },
            {
                "id": "yandex_q13", "title": "Яндекс Плюс",
                "story": "Реклама: 'Яндекс Плюс — всё, что нужно, в одной подписке.' Клиент не понимает зачем платить за то, что у Яндекса бесплатно...",
                "question": "Что входит в подписку Яндекс Плюс и зачем она нужна?",
                "options": [
                    "Только ускоренная загрузка поиска",
                    "Пакет сервисов: Яндекс Музыка, Кинопоиск, кешбэк в такси и Маркете, доп. место в Диске",
                    "Безлимитный мобильный интернет",
                    "Скидки в магазинах-партнёрах Яндекса",
                ],
                "correct": 1, "xp": 120, "coins": 80, "rep": 130,
                "explanation": "Верно! Яндекс Плюс объединяет доступ к музыке, кино, кешбэк в такси и доставке, облачное хранилище. Это классическая модель bundle: пользователь платит одну сумму вместо нескольких отдельных подписок. Удерживает в экосистеме.",
            },
            {
                "id": "yandex_q14", "title": "MAU — аудитория",
                "story": "В отчёте Яндекса: 'MAU вырос до 100 млн пользователей.' Аналитик говорит: это главный показатель. Почему?",
                "question": "Что такое MAU и почему это ключевая метрика для технологических компаний?",
                "options": [
                    "Monthly Annual Users — пользователи, оплатившие годовую подписку",
                    "Monthly Active Users — ежемесячная активная аудитория; больше аудитория = больше рекламных доходов",
                    "Maximum Available Users — потенциальный рынок",
                    "Mobile Application Users — пользователи мобильного приложения",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 155,
                "explanation": "Правильно! MAU (Monthly Active Users) — количество уникальных пользователей за месяц. Чем больше MAU, тем больше данных о поведении, тем точнее таргетинг рекламы, тем выше выручка. Инвесторы следят за этим показателем как индикатором роста.",
            },
            {
                "id": "yandex_q15", "title": "Данные — новая нефть",
                "story": "Философ технологий говорит: 'Данные — это нефть XXI века.' Яндекс, как технологическая компания, понимает это лучше всех...",
                "question": "Почему данные о пользователях являются ключевым активом технологических компаний?",
                "options": [
                    "Данные можно продать напрямую третьим лицам за деньги",
                    "Данные позволяют точно таргетировать рекламу — чем точнее, тем дороже клик",
                    "Данные нужны только для улучшения продуктов, не для монетизации",
                    "Большие данные снижают себестоимость серверов",
                ],
                "correct": 1, "xp": 190, "coins": 130, "rep": 190,
                "explanation": "Верно! Яндекс знает что пользователь ищет, куда едет, что смотрит, что покупает. Это позволяет показывать рекламу именно тогда, когда человек готов купить. CPM (стоимость тысячи показов) у Яндекса выше чем у обычных СМИ именно благодаря данным.",
            },
        ],
    },
    "magnit": {
        "name": "МАГНИТ-МЕГАПОЛИС",
        "emoji": "🛒",
        "sector": "Ритейл",
        "description": (
            "Одна из крупнейших розничных сетей России.\n"
            "Более <b>27 000 магазинов</b> по всей стране.\n"
            "Основан в Краснодаре в 1994 году Сергеем Галицким."
        ),
        "income_per_hour": 18,
        "rep_rank": ["Новичок", "Знакомый", "Доверенный", "Партнёр", "Легенда"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 10,
        "quests": [
            {
                "id": "magnit_q1", "title": "Из Краснодара в топ",
                "story": "В зале истории МАГНИТ-МЕГАПОЛИСА — фото первого магазина 1994 года. Маленькая точка стала сетью из 27 000 магазинов...",
                "question": "Где и когда основан Магнит, и кто его создатель?",
                "options": [
                    "Москва, 1999, Михаил Фридман",
                    "Краснодар, 1994, Сергей Галицкий",
                    "Санкт-Петербург, 2000, Алексей Мордашов",
                    "Екатеринбург, 1997, Игорь Ким",
                ],
                "correct": 1, "xp": 120, "coins": 85, "rep": 140,
                "explanation": "Правильно! Сергей Галицкий основал компанию в Краснодаре как оптового поставщика бытовой химии. В 1998 году открыл первый магазин 'у дома'. В 2013 году стал богатейшим ритейлером России. В 2018 продал долю ВТБ.",
            },
            {
                "id": "magnit_q2", "title": "Форматы магазинов",
                "story": "На схеме магазинов Магнита — несколько типов: маленький 'у дома', большой гипермаркет, аптека, косметика... Какой формат главный?",
                "question": "Какой формат является основным для Магнита по количеству точек?",
                "options": ["Магнит Семейный (гипермаркеты)", "Магнит у дома (~14 000 магазинов)", "Магнит Аптека", "Магнит Косметик"],
                "correct": 1, "xp": 130, "coins": 90, "rep": 145,
                "explanation": "Верно! Магазины 'у дома' — ~14 000 из 27 000+ точек. Это небольшие магазины шаговой доступности (300-600 кв.м), ориентированные на ежедневные покупки. Стратегия: быть рядом с домом каждого покупателя.",
            },
            {
                "id": "magnit_q3", "title": "LFL — органический рост",
                "story": "Аналитик: 'LFL Магнита за квартал вырос на 8%.' Это хорошо? Что это вообще значит?",
                "question": "Что такое LFL (like-for-like) рост в ритейле?",
                "options": [
                    "Рост общей выручки сети включая новые магазины",
                    "Рост продаж в одних и тех же магазинах год к году — без учёта новых открытий",
                    "Сравнение с конкурентом (Like-for-Like = 'один к одному')",
                    "Процент постоянных покупателей в программе лояльности",
                ],
                "correct": 1, "xp": 170, "coins": 115, "rep": 170,
                "explanation": "Правильно! LFL показывает органический рост: стали ли магазины работать лучше, а не просто открылись новые. LFL +8% означает: одни и те же магазины продали на 8% больше. Это ключевая метрика здоровья ритейлера.",
            },
            {
                "id": "magnit_q4", "title": "Поглощение Дикси",
                "story": "2021 год. Новость: 'Магнит покупает Дикси за 92 млрд рублей.' 2 500 магазинов в одно мгновение. Зачем?",
                "question": "Что Магнит приобрёл, купив торговую сеть Дикси в 2021 году?",
                "options": [
                    "Логистическую инфраструктуру и склады Дикси",
                    "~2 500 магазинов и рыночную долю в Москве и Северо-Западе",
                    "Собственные торговые марки (СТМ) Дикси",
                    "Технологическую платформу Дикси для e-commerce",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Верно! Дикси — ~2 500 магазинов преимущественно в Москве и Санкт-Петербурге. Для Магнита это был шанс усилить позиции в двух крупнейших городах, где исторически уступал X5 Group. Консолидация ритейла — мировой тренд.",
            },
            {
                "id": "magnit_q5", "title": "FMCG — что это",
                "story": "На конференции ритейлеров слышишь термин FMCG каждые пять минут. Клиент не понимает о чём речь...",
                "question": "Что такое FMCG и почему этот сегмент важен для Магнита?",
                "options": [
                    "Federal Market Goods Control — государственный контроль цен",
                    "Fast Moving Consumer Goods — товары повседневного спроса (еда, бытовая химия, косметика)",
                    "Financial Management & Consumer Growth — финансовая модель роста",
                    "Freight Market Goods Certificate — сертификат качества продуктов",
                ],
                "correct": 1, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Правильно! FMCG — быстрооборачиваемые товары: продукты питания, напитки, бытовая химия, косметика. Магнит специализируется на FMCG. Особенность: низкая маржа на единицу товара, но огромный объём продаж и высокая частота покупок.",
            },
            {
                "id": "magnit_q6", "title": "Против X5",
                "story": "В таблице конкурентного анализа: X5 Group vs Магнит. Какой из брендов X5 является прямым конкурентом Магнита у дома?",
                "question": "Что такое X5 Group и под какими брендами она работает?",
                "options": [
                    "АШАН и Метро — французский ритейл",
                    "Пятёрочка и Перекрёсток — главные конкуренты Магнита в России",
                    "Лента и ОКей — гипермаркеты",
                    "ВкусВилл и Азбука Вкуса — premium сегмент",
                ],
                "correct": 1, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Верно! X5 Group управляет Пятёрочкой (формат у дома, прямой конкурент Магнита) и Перекрёстком (супермаркеты). X5 и Магнит — два крупнейших продуктовых ритейлера России, вместе контролируют ~30%+ рынка.",
            },
            {
                "id": "magnit_q7", "title": "Трафик в магазин",
                "story": "Директор магазина: 'Сегодня трафик 800 человек, средний чек 650 рублей.' Это хорошо?",
                "question": "Что такое 'трафик' в ритейле и почему он важен?",
                "options": [
                    "Интенсивность движения транспорта рядом с магазином",
                    "Количество покупателей в магазине — главный индикатор привлекательности торговой точки",
                    "Объём товаров, поступивших со склада",
                    "Количество позиций в ассортименте",
                ],
                "correct": 1, "xp": 130, "coins": 90, "rep": 140,
                "explanation": "Правильно! Выручка = Трафик × Средний чек. Снижение трафика — сигнал проблем: конкуренты, неудачное расположение, ценовой имидж. Магнит отслеживает трафик в режиме реального времени по каждой точке.",
            },
            {
                "id": "magnit_q8", "title": "Холодная цепь",
                "story": "На складе Магнита — огромные рефрижераторы для свежих продуктов. Логист объясняет: 'Без холодной цепи мы потеряем весь скоропорт'...",
                "question": "Почему логистика и 'холодная цепь' является конкурентным преимуществом в продуктовом ритейле?",
                "options": [
                    "Холодные склады снижают пожароопасность",
                    "Контроль температуры от склада до полки сохраняет свежесть — критично для скоропортящихся товаров",
                    "Законодательство требует хранить все товары при низкой температуре",
                    "Холодные склады дешевле тёплых в обслуживании",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 155,
                "explanation": "Верно! Холодная цепь (cold chain) — непрерывное хранение при нужной температуре от производителя до покупателя. Магнит инвестировал в собственные рефрижераторные склады и транспорт. Это снижает потери и позволяет торговать свежими продуктами с более высокой маржой.",
            },
            {
                "id": "magnit_q9", "title": "Собственные торговые марки",
                "story": "На полке рядом с Coca-Cola стоит напиток с логотипом Магнита по цене вдвое дешевле. Это СТМ...",
                "question": "Что такое СТМ (собственные торговые марки) и зачем они Магниту?",
                "options": [
                    "Товары по сниженным ценам от поставщиков-партнёров",
                    "Товары под маркой самого Магнита — более высокая маржа и лояльность к сети",
                    "Сертифицированные товары с маркой 'Одобрено Магнитом'",
                    "Товары только российского производства без импортных ингредиентов",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Правильно! СТМ (private label) позволяет Магниту получать маржу и производителя и ритейлера. Покупатель получает низкую цену, Магнит — высокую прибыль, лояльность (купить такой товар можно только в Магните). Доля СТМ у Магнита ~30% — это много.",
            },
            {
                "id": "magnit_q10", "title": "Инфляция и ритейл",
                "story": "Инфляция 10%. Клиент: 'Магниту хорошо — цены растут, значит и выручка растёт?' Это так?",
                "question": "Как высокая инфляция влияет на ритейлера?",
                "options": [
                    "Только позитивно — выручка растёт автоматически",
                    "Двояко: выручка в рублях растёт, но покупательная способность падает, трафик может снизиться",
                    "Только негативно — издержки растут быстрее цен",
                    "Нейтрально — ритейл защищён от инфляции контрактами с поставщиками",
                ],
                "correct": 1, "xp": 175, "coins": 120, "rep": 175,
                "explanation": "Верно! Инфляция увеличивает рублёвую выручку но снижает реальные доходы покупателей. Они начинают экономить, переключаются на дешёвые товары (торговля вниз). Ритейлер с сильными СТМ и форматом дискаунтера выигрывает: покупатели приходят к нему за экономией.",
            },
            {
                "id": "magnit_q11", "title": "Маржа в ритейле",
                "story": "Технологическая компания имеет EBITDA margin 30%. Магнит — 7%. Магнит плохо работает?",
                "question": "Почему EBITDA margin в продуктовом ритейле обычно 5-9%, а не 20-30%?",
                "options": [
                    "Ритейл неэффективен — слишком много сотрудников",
                    "Низкая маржинальность продуктов питания + высокие операционные расходы (аренда, логистика, персонал)",
                    "Государство ограничивает наценки на продовольственные товары",
                    "Ритейлеры намеренно занижают маржу чтобы не платить налоги",
                ],
                "correct": 1, "xp": 170, "coins": 115, "rep": 175,
                "explanation": "Правильно! Продуктовый ритейл — высококонкурентный бизнес с тонкой маржой. Наценка на продукты 15-25%, из которых нужно оплатить аренду, зарплаты, логистику, электричество, потери. Зарабатывают на объёме и оборачиваемости, а не на марже.",
            },
            {
                "id": "magnit_q12", "title": "Маркетплейс Магнит",
                "story": "Новость: 'Магнит запускает маркетплейс.' Зачем продуктовому ритейлеру превращаться в интернет-магазин?",
                "question": "Почему Магнит развивает маркетплейс и онлайн-торговлю?",
                "options": [
                    "Потому что государство обязало крупные сети иметь онлайн-канал",
                    "Дополнительный канал продаж + монетизация трафика и данных существующих покупателей",
                    "Чтобы конкурировать с Wildberries в одежде и электронике",
                    "Маркетплейс снижает потребность в физических магазинах",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 155,
                "explanation": "Верно! Данные о покупках 80 млн покупателей Магнита — огромный актив. Маркетплейс позволяет монетизировать эту аудиторию через нефудовые категории (где маржа выше) и комиссии от сторонних продавцов. Офлайн-трафик конвертируется в онлайн-покупки.",
            },
            {
                "id": "magnit_q13", "title": "Дивиденды vs рост",
                "story": "Инвестор: 'Магнит платит хорошие дивиденды. Но конкуренты открывают сотни магазинов в год. Что важнее?' ",
                "question": "Что предпочтительнее для зрелого ритейлера — платить дивиденды или инвестировать в рост?",
                "options": [
                    "Всегда рост — дивиденды не нужны инвесторам",
                    "Зависит от фазы: рост на зрелом рынке неэффективен — лучше вернуть деньги акционерам",
                    "Всегда дивиденды — покупатели любят стабильность",
                    "Нужно делать и то и другое в равных пропорциях",
                ],
                "correct": 1, "xp": 190, "coins": 130, "rep": 190,
                "explanation": "Верно! Магнит — зрелая сеть на насыщенном рынке. Открывать 1 000 магазинов в год как в 2010-е уже невозможно без потери качества. Лучше генерировать стабильный FCF и возвращать его акционерам. Дивидендная доходность Магнита часто 8-12%.",
            },
            {
                "id": "magnit_q14", "title": "Аптека как синергия",
                "story": "Заходя в Магнит, ты замечаешь встроенную аптеку. Это случайность или стратегия?",
                "question": "Какова стратегическая цель развития сети Магнит Аптека?",
                "options": [
                    "Диверсификация — аптеки приносят больше прибыли чем продукты",
                    "Дополнительный трафик и продажи на существующем footprint магазинов",
                    "Выполнение требований государства о доступности лекарств",
                    "Конкуренция с сетью Ригла и Аптечной сетью 36,6",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 155,
                "explanation": "Правильно! Аптека в магазине увеличивает средний визит: покупатель зашёл за лекарством — купил и продукты. Синергия трафика — ключевой принцип. Магнит Аптека (~1 500 точек) использует существующую недвижимость и логистику сети.",
            },
            {
                "id": "magnit_q15", "title": "ROA ритейлера",
                "story": "У Магнита ROA (рентабельность активов) — 4%. У технологической компании — 20%. Магнит неэффективен?",
                "question": "Что такое ROA и почему его нельзя сравнивать у ритейлера и технологической компании?",
                "options": [
                    "ROA — это процент онлайн-продаж от общей выручки",
                    "ROA = прибыль / активы: у ритейла огромные физические активы (склады, оборудование), у технологий — нематериальные",
                    "ROA показывает долю рынка компании",
                    "ROA — только для банков и финансовых компаний",
                ],
                "correct": 1, "xp": 180, "coins": 120, "rep": 180,
                "explanation": "Верно! Ритейлер держит тысячи магазинов, склады, транспорт — огромные активы. Технологическая компания зарабатывает на коде и данных — активов мало. Поэтому ROA у ритейла структурно ниже. Сравнивать нужно только внутри сектора.",
            },
        ],
    },
    "novatek": {
        "name": "НОВАТЭК-АРКТИКА",
        "emoji": "❄️",
        "sector": "СПГ",
        "description": (
            "Крупнейший частный производитель газа в России.\n"
            "Флагман российского <b>СПГ-направления</b> (Ямал СПГ, Арктик СПГ-2).\n"
            "Основан в 1994 году Леонидом Михельсоном."
        ),
        "income_per_hour": 25,
        "rep_rank": ["Новичок", "Знакомый", "Доверенный", "Партнёр", "Легенда"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 12,
        "quests": [
            {
                "id": "novatek_q1", "title": "Частный газовый гигант",
                "story": "У входа в НОВАТЭК-АРКТИКА — ледяная скульптура арктического медведя. Охранник, как всегда, задаёт вопрос...",
                "question": "Кто основал НОВАТЭК и что делает его уникальным среди российских газодобытчиков?",
                "options": [
                    "Алексей Миллер; НОВАТЭК — государственная компания как и Газпром",
                    "Леонид Михельсон; НОВАТЭК — крупнейший частный производитель газа в России",
                    "Вагит Алекперов; НОВАТЭК — дочерняя компания ЛУКОЙЛа",
                    "Игорь Сечин; НОВАТЭК — конкурент Роснефти на газовом рынке",
                ],
                "correct": 1, "xp": 130, "coins": 90, "rep": 145,
                "explanation": "Правильно! Леонид Михельсон основал НОВАТЭК в 1994 году. Это крупнейшая частная газодобывающая компания в России. В отличие от Газпрома (государство) и ЛУКОЙЛа (нефть), НОВАТЭК специализируется на природном газе и СПГ как частная компания.",
            },
            {
                "id": "novatek_q2", "title": "СПГ: газ в жидкости",
                "story": "Инженер объясняет: 'Мы превращаем газ в жидкость и везём его танкерами куда угодно — без трубопроводов.' Почему это революционно?",
                "question": "В чём главное преимущество СПГ (сжиженного природного газа) перед трубопроводным?",
                "options": [
                    "СПГ дешевле трубопроводного газа в производстве",
                    "СПГ не требует фиксированной инфраструктуры — танкер везёт газ в любую точку мира",
                    "СПГ более калорийный и эффективный как топливо",
                    "СПГ безопаснее хранить чем сжатый газ в трубопроводах",
                ],
                "correct": 1, "xp": 170, "coins": 115, "rep": 170,
                "explanation": "Верно! Трубопровод — это фиксированный маршрут: из России в Германию, и никуда больше. СПГ-танкер может отплыть в Японию, Индию, Францию — туда где цена выше. Это кардинально меняет геополитику газа: продавец и покупатель могут меняться.",
            },
            {
                "id": "novatek_q3", "title": "Ямал СПГ",
                "story": "На карте Арктики — огромный завод на полуострове Ямал. Это флагманский проект НОВАТЭКа...",
                "question": "Что такое проект Ямал СПГ и каковы его масштабы?",
                "options": [
                    "Разведочная скважина в Карском море",
                    "Завод по сжижению газа на Ямале: 3 линии, ~16,5 млн тонн СПГ в год",
                    "Газопровод из Ямала в Китай через Монголию",
                    "Хранилище стратегических запасов газа",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Правильно! Ямал СПГ (запущен 2017-2018) — одни из крупнейших СПГ-заводов в мире. Три технологические линии общей мощностью ~16,5 млн тонн/год. Партнёры: TotalEnergies (20%), CNPC (20%), Silk Road Fund (9,9%). Продукция идёт в Азию и Европу.",
            },
            {
                "id": "novatek_q4", "title": "Арктик СПГ-2 под угрозой",
                "story": "2023 год. Новость: 'Арктик СПГ-2 остановлен — танкеров нет.' Что произошло с флагманским новым проектом?",
                "question": "Почему проект Арктик СПГ-2 столкнулся с серьёзными трудностями после 2022 года?",
                "options": [
                    "Месторождение оказалось менее богатым чем предполагалось",
                    "Западные санкции заблокировали поставку специализированных СПГ-танкеров и технологий",
                    "Партнёры из Китая вышли из проекта",
                    "Арктические льды не позволили начать добычу",
                ],
                "correct": 1, "xp": 200, "coins": 140, "rep": 200,
                "explanation": "Правильно! Для Арктик СПГ-2 заказаны специальные ледовые танкеры класса Arc7. Из-за санкций южнокорейские верфи отказались от строительства. НОВАТЭК пытается создать собственное производство танкеров. Один СПГ-танкер стоит $300-400 млн — это огромная проблема.",
            },
            {
                "id": "novatek_q5", "title": "НОВАТЭК vs Газпром",
                "story": "Клиент: 'Оба добывают газ. В чём разница — купить акции Газпрома или НОВАТЭКа?'",
                "question": "Чем принципиально отличается НОВАТЭК от Газпрома как инвестиция?",
                "options": [
                    "НОВАТЭК добывает больше газа — просто малоизвестная компания",
                    "НОВАТЭК частная, платит регулярные дивиденды, ориентирована на СПГ — более предсказуемая; Газпром государственный с политическими рисками",
                    "НОВАТЭК торгуется только в Лондоне, а не на Мосбирже",
                    "Разницы нет — обе зависят от цены газа",
                ],
                "correct": 1, "xp": 190, "coins": 130, "rep": 190,
                "explanation": "Верно! Инвесторы традиционно оценивают НОВАТЭК дороже Газпрома по мультипликаторам: частная компания с предсказуемыми дивидендами (≥50% прибыли), СПГ-ориентация (глобальный рынок), менеджмент-команда без политического вмешательства.",
            },
            {
                "id": "novatek_q6", "title": "Покупатели СПГ",
                "story": "Логист НОВАТЭКа: 'Большинство танкеров идут на восток.' Куда именно и почему?",
                "question": "Кто является главными покупателями российского СПГ от НОВАТЭКа?",
                "options": [
                    "Германия и Франция — традиционный рынок",
                    "Китай, Япония, Южная Корея — Азия платит premium за СПГ",
                    "США — крупнейший потребитель газа в мире",
                    "Турция — ближайший рынок по Черноморскому маршруту",
                ],
                "correct": 1, "xp": 150, "coins": 100, "rep": 155,
                "explanation": "Правильно! Азиатский рынок (Китай, Япония, Корея) традиционно платит за СПГ больше чем Европа — из-за дефицита собственной добычи и расстояния от других источников. После 2022 года Европа также стала покупать больше СПГ, но азиатский premium сохраняется.",
            },
            {
                "id": "novatek_q7", "title": "Температура сжижения",
                "story": "Инженер завода объясняет процесс: 'Мы охлаждаем газ до критической температуры — и он становится жидким.' До какой?",
                "question": "При какой приблизительной температуре природный газ (метан) сжижается?",
                "options": ["−50°C", "−100°C", "−162°C", "−200°C"],
                "correct": 2, "xp": 110, "coins": 75, "rep": 120,
                "explanation": "Правильно — около −162°C! При такой температуре метан переходит в жидкое состояние, объём уменьшается в ~600 раз. Именно поэтому танкер может везти огромное количество газа — в виде СПГ. Поддержание температуры во время транспортировки — ключевая технология.",
            },
            {
                "id": "novatek_q8", "title": "TTF и СПГ",
                "story": "Цена СПГ в Азии: $15/МБту. TTF в Европе: $12/МБту. Куда пойдёт следующий танкер?",
                "question": "Как цены на СПГ связаны с газовыми хабами и нефтью?",
                "options": [
                    "Цена СПГ фиксирована государством на 10 лет вперёд",
                    "Долгосрочные контракты часто привязаны к Brent или TTF; спот-цены определяет рынок",
                    "СПГ всегда дороже трубопроводного газа на 100%",
                    "Цена СПГ зависит только от расстояния транспортировки",
                ],
                "correct": 1, "xp": 175, "coins": 120, "rep": 175,
                "explanation": "Верно! Долгосрочные контракты (~70% рынка) привязаны к нефтяным ценам (Brent) или газовым хабам (TTF, Henry Hub). Спотовый рынок (~30%) более волатилен. В 2022 году европейский TTF достигал $70/МБту — в 10 раз выше нормы из-за дефицита.",
            },
            {
                "id": "novatek_q9", "title": "Арктика — стратегия",
                "story": "Политик говорит: 'Арктика — это кладовая России XXI века.' Как это связано с НОВАТЭКом?",
                "question": "Почему Арктика является стратегическим приоритетом для СПГ-проектов НОВАТЭКа?",
                "options": [
                    "В Арктике нет конкурентов — другие страны не добывают там газ",
                    "Крупнейшие запасы газа в России расположены в Арктике; Северный морской путь сокращает маршрут в Азию",
                    "Арктический климат идеально подходит для хранения СПГ",
                    "Государство субсидирует арктические проекты на 100%",
                ],
                "correct": 1, "xp": 170, "coins": 115, "rep": 170,
                "explanation": "Правильно! Ямал и Гыданский полуострова содержат триллионы кубометров газа. Северный морской путь из России в Японию на 40% короче маршрута через Суэцкий канал. Это ключевое конкурентное преимущество НОВАТЭКа перед катарским и американским СПГ.",
            },
            {
                "id": "novatek_q10", "title": "Своя технология",
                "story": "После санкций НОВАТЭК не смог получить западное оборудование для сжижения газа. Что они сделали?",
                "question": "Как НОВАТЭК ответил на санкции против СПГ-технологий?",
                "options": [
                    "Закрыл все проекты до снятия санкций",
                    "Разработал отечественную технологию сжижения 'Арктический каскад' на российском оборудовании",
                    "Перешёл на добычу нефти вместо газа",
                    "Продал технологии Китаю в обмен на китайское оборудование",
                ],
                "correct": 1, "xp": 200, "coins": 140, "rep": 200,
                "explanation": "Верно! НОВАТЭК разрабатывает собственную технологию сжижения 'Арктический каскад' с использованием российских и частично китайских компонентов. Это сложнейшая задача — создать за несколько лет то, что западные компании развивали десятилетиями.",
            },
            {
                "id": "novatek_q11", "title": "Акционеры НОВАТЭКа",
                "story": "В реестре акционеров НОВАТЭКа — знакомые имена: Михельсон, Тимченко, TotalEnergies. Это необычная структура для российской компании...",
                "question": "Кто является крупнейшими акционерами НОВАТЭКа?",
                "options": [
                    "Государство (~75%) и миноритарные инвесторы",
                    "Михельсон (~26%), Тимченко (~23%), TotalEnergies (~19%), остальные — free float",
                    "Газпром (~50%) и иностранные инвесторы",
                    "ВТБ и Сбербанк через дочерние структуры",
                ],
                "correct": 1, "xp": 140, "coins": 95, "rep": 150,
                "explanation": "Правильно! Структура акционеров НОВАТЭКа уникальна: два основателя (~49%), крупный западный партнёр TotalEnergies (~19%) и значительный free float. Государство не контролирует компанию напрямую — это принципиальное отличие от Газпрома.",
            },
            {
                "id": "novatek_q12", "title": "Дивиденды НОВАТЭКа",
                "story": "Инвестор: 'НОВАТЭК платит дивиденды дважды в год. Как они считают сколько платить?'",
                "question": "Какова дивидендная политика НОВАТЭКа?",
                "options": [
                    "Фиксированный дивиденд 50 рублей на акцию в год",
                    "Не менее 50% чистой прибыли по МСФО, выплаты дважды в год",
                    "100% FCF как у ЛУКОЙЛа",
                    "Дивиденды только если цена газа выше $10/МБту",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Верно! НОВАТЭК платит ≥50% прибыли по МСФО, дважды в год — промежуточный и финальный дивиденд. Это предсказуемая и щедрая политика. Дивидендная доходность обычно 4-6%, плюс компания стабильно наращивает выплаты год к году.",
            },
            {
                "id": "novatek_q13", "title": "Северный морской путь",
                "story": "На глобусе в офисе НОВАТЭКа — маршруты арктических танкеров. Путь через Арктику намного короче обычного...",
                "question": "В чём преимущество Северного морского пути для экспорта СПГ из России?",
                "options": [
                    "Не нужно платить за проход через Суэцкий канал",
                    "Маршрут из России в Азию на ~40% короче, чем через Суэцкий канал — экономия времени и топлива",
                    "Арктика вне юрисдикции международных санкций",
                    "В Арктике можно плыть без специальных разрешений",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 165,
                "explanation": "Правильно! Путь из Ямала в Японию через Арктику — ~14 000 км против ~23 000 км через Суэц. Это ~40% экономия расстояния и ~10-15 дней времени. Для СПГ-танкера такая экономия означает 2-3 дополнительных рейса в год — существенное конкурентное преимущество.",
            },
            {
                "id": "novatek_q14", "title": "Почему дороже Газпрома",
                "story": "Таблица P/E: НОВАТЭК — 12, Газпром — 4. НОВАТЭК в три раза дороже. Почему инвесторы платят больше?",
                "question": "Почему НОВАТЭК исторически торгуется с премией к Газпрому по мультипликаторам?",
                "options": [
                    "НОВАТЭК добывает газа больше чем Газпром",
                    "Частная компания + предсказуемые дивиденды + рост СПГ-проектов + нет политического вмешательства",
                    "Акций НОВАТЭКа меньше в обращении — искусственный дефицит",
                    "НОВАТЭК платит более высокие дивиденды в абсолютном выражении",
                ],
                "correct": 1, "xp": 195, "coins": 135, "rep": 195,
                "explanation": "Верно! Инвесторы готовы платить premium за качество корпоративного управления, предсказуемость и рост. НОВАТЭК — единственный крупный частный газодобытчик в России. Газпром дёшев не без причины: политические риски, непредсказуемые дивиденды, огромный долг.",
            },
            {
                "id": "novatek_q15", "title": "СПГ и климат",
                "story": "Экоактивист протестует у штаб-квартиры: 'СПГ — такой же вредный как уголь!' НОВАТЭК возражает...",
                "question": "Почему природный газ (включая СПГ) называют 'переходным топливом' в климатической повестке?",
                "options": [
                    "Газ полностью безвреден — не выделяет CO₂",
                    "При сжигании газ выделяет ~45% меньше CO₂ чем уголь — мост к возобновляемой энергетике",
                    "Газ — это биотопливо, получаемое из органических отходов",
                    "Газ не требует добычи — берётся прямо из атмосферы",
                ],
                "correct": 1, "xp": 180, "coins": 120, "rep": 180,
                "explanation": "Правильно! Газ при сжигании выделяет ~45% меньше CO₂ чем уголь и ~25% меньше чем нефть. Поэтому страны используют его как 'мост' при переходе от угля к возобновляемым источникам. Именно это создаёт спрос на СПГ в ближайшие 20-30 лет.",
            },
        ],
    },
}

# ── World locations (filled by Task 2) ────────────────────────────────────────

WORLD_LOCATIONS: dict[str, dict] = {
    "apple": {
        "name": "APPLE-ПАРК",
        "emoji": "🍎",
        "sector": "Технологии (США)",
        "description": (
            "Штаб-квартира Apple в Купертино, Калифорния.\n"
            "Капитализация: <b>более $3 трлн</b> — первая компания в истории.\n"
            "Основана в 1976 году Стивом Джобсом, Стивом Возняком и Роном Уэйном."
        ),
        "income_per_hour": 15,
        "rep_rank": ["Турист", "Фанат", "Разработчик", "Инсайдер", "Визионер"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 20,
        "quests": [
            {
                "id": "apple_q1",
                "title": "Первый Macintosh",
                "story": "1984 год. Реклама Super Bowl изменила индустрию навсегда. Маркетолог в APPLE-ПАРКЕ спрашивает тебя...",
                "question": "В каком году Apple представила первый Macintosh?",
                "options": ["1976", "1980", "1984", "1989"],
                "correct": 2, "xp": 150, "coins": 100, "rep": 150,
                "explanation": "Верно! 24 января 1984 года Стив Джобс представил первый Macintosh после легендарной рекламы «1984» на Super Bowl. Это был первый массовый ПК с графическим интерфейсом и мышью.",
            },
            {
                "id": "apple_q2",
                "title": "Капитализация $1 трлн",
                "story": "Аналитик в торговом зале APPLE-ПАРКА смотрит на биржевой экран: 'Мы только что переписали историю!'",
                "question": "В каком году Apple стала первой компанией с капитализацией $1 трлн?",
                "options": ["2014", "2016", "2018", "2020"],
                "correct": 2, "xp": 160, "coins": 110, "rep": 155,
                "explanation": "Правильно! В августе 2018 года Apple стала первой публичной компанией США, достигшей $1 трлн капитализации. $2 трлн — 2020, $3 трлн — 2022.",
            },
            {
                "id": "apple_q3",
                "title": "App Store комиссия",
                "story": "Разработчик приложений жалуется в Apple-кафе: 'Они забирают слишком много от каждой продажи!'",
                "question": "Какую комиссию App Store берёт с разработчиков за продажи приложений (стандартная ставка)?",
                "options": ["10%", "15%", "30%", "50%"],
                "correct": 2, "xp": 170, "coins": 120, "rep": 160,
                "explanation": "Верно — 30%. Это стандартная комиссия App Store, которая вызвала антимонопольные претензии от Epic Games и Spotify. Для малых разработчиков (выручка <$1 млн/год) действует льготная ставка 15%.",
            },
            {
                "id": "apple_q4",
                "title": "iPhone — революция",
                "story": "Музей в APPLE-ПАРКЕ. Витрина с первым iPhone. Экскурсовод спрашивает группу...",
                "question": "Кто представил первый iPhone в 2007 году?",
                "options": ["Тим Кук", "Стив Возняк", "Стив Джобс", "Джони Айв"],
                "correct": 2, "xp": 120, "coins": 80, "rep": 130,
                "explanation": "Стив Джобс представил первый iPhone 9 января 2007 года на MacWorld. Он назвал его «iPod, телефон и коммуникатор в одном». Это событие перевернуло индустрию мобильных телефонов.",
            },
            {
                "id": "apple_q5",
                "title": "Маржинальность Apple",
                "story": "CFO Apple докладывает на совете директоров: 'Наша маржа — лучшая в индустрии.'",
                "question": "Какова примерная валовая маржа Apple по итогам 2023 года?",
                "options": ["25%", "35%", "45%", "55%"],
                "correct": 2, "xp": 190, "coins": 135, "rep": 180,
                "explanation": "Правильно — около 45%! Apple удерживает самую высокую маржу среди tech-гигантов благодаря экосистеме, сервисам (App Store, iCloud, Apple Music) с маржой 70%+, и ценовой силе бренда.",
            },
            {
                "id": "apple_q6",
                "title": "Дивиденды Apple",
                "story": "Инвестор на встрече акционеров: 'Я помню, когда Apple вообще не платила дивиденды...'",
                "question": "В каком году Apple возобновила выплату дивидендов (после перерыва с 1995 года)?",
                "options": ["2008", "2010", "2012", "2015"],
                "correct": 2, "xp": 155, "coins": 105, "rep": 155,
                "explanation": "В 2012 году Apple возобновила дивиденды — впервые за 17 лет. Тим Кук также запустил масштабную программу buyback. С тех пор Apple вернула акционерам более $700 млрд через дивиденды и обратный выкуп.",
            },
            {
                "id": "apple_q7",
                "title": "Apple Silicon",
                "story": "Инженер демонстрирует новый чип: 'Мы больше не зависим от Intel!'",
                "question": "Как называется первый процессор Apple собственной разработки для Mac, выпущенный в 2020 году?",
                "options": ["Apple A14", "Apple M1", "Apple X1", "Apple S1"],
                "correct": 1, "xp": 165, "coins": 115, "rep": 165,
                "explanation": "Apple M1 — первый процессор Apple Silicon для Mac, представленный в ноябре 2020 года. Он превзошёл чипы Intel по производительности на ватт и ознаменовал конец зависимости Apple от x86.",
            },
            {
                "id": "apple_q8",
                "title": "Сервисы Apple",
                "story": "Аналитик Goldman Sachs: 'Самое интересное в Apple сейчас — не железо...'",
                "question": "Какой сегмент Apple растёт быстрее всего и имеет маржу выше 70%?",
                "options": ["iPhone", "Mac", "Services (сервисы)", "Wearables"],
                "correct": 2, "xp": 185, "coins": 130, "rep": 175,
                "explanation": "Правильно — Services! App Store, iCloud, Apple Music, Apple TV+, Apple Pay — все эти сервисы генерируют маржу 70%+ и растут на 15-20% в год. В 2023 году выручка от сервисов превысила $85 млрд.",
            },
            {
                "id": "apple_q9",
                "title": "Доля рынка смартфонов",
                "story": "Маркетолог Apple: 'Мы не лидеры по объёму, но лидеры по доходам.'",
                "question": "Какую долю мирового рынка смартфонов по объёму занимает Apple (2023)?",
                "options": ["5-8%", "15-20%", "30-35%", "45-50%"],
                "correct": 1, "xp": 175, "coins": 120, "rep": 170,
                "explanation": "Apple занимает ~17-20% рынка смартфонов по объёму, но 80%+ прибыли всего рынка. Парадокс Apple: меньше телефонов, но несравнимо больше денег. Samsung продаёт больше, Apple зарабатывает больше.",
            },
            {
                "id": "apple_q10",
                "title": "Основатели Apple",
                "story": "Один из трёх основателей Apple продал свою долю за $800 всего через несколько недель после основания...",
                "question": "Кто продал свою 10% долю в Apple за $800 в 1976 году, отказавшись от миллиардов?",
                "options": ["Стив Джобс", "Стив Возняк", "Рон Уэйн", "Майк Марккула"],
                "correct": 2, "xp": 200, "coins": 140, "rep": 195,
                "explanation": "Рон Уэйн — третий основатель Apple — продал свои 10% за $800, опасаясь рисков. Сегодня эта доля стоила бы более $300 млрд. Это один из самых дорогостоящих решений в истории бизнеса.",
            },
            {
                "id": "apple_q11",
                "title": "Apple Watch",
                "story": "На презентации нового Apple Watch CEO рассказывает о медицинских функциях...",
                "question": "В каком году Apple запустила Apple Watch?",
                "options": ["2013", "2015", "2017", "2019"],
                "correct": 1, "xp": 140, "coins": 95, "rep": 145,
                "explanation": "Apple Watch вышел в апреле 2015 года. Сейчас это крупнейший продавец умных часов в мире с долей ~30% рынка. Медицинские функции (ЭКГ, SpO2, обнаружение падений) сделали его медицинским устройством de facto.",
            },
            {
                "id": "apple_q12",
                "title": "P/E Apple",
                "story": "Инвестор сравнивает мультипликаторы: 'Apple стоит дорого, но держу её уже 15 лет...'",
                "question": "Какой P/E (цена/прибыль) типичен для акций Apple в последние годы?",
                "options": ["5-10x", "15-20x", "25-35x", "50-70x"],
                "correct": 2, "xp": 180, "coins": 125, "rep": 175,
                "explanation": "Apple торгуется с P/E ~28-32x — дороже рынка (S&P 500 ~20x), но дешевле других tech-гигантов. Инвесторы платят премию за стабильность экосистемы, высокие buyback и предсказуемый рост сервисов.",
            },
            {
                "id": "apple_q13",
                "title": "Apple в Китае",
                "story": "Аналитик: 'Китай — ключевой рынок для Apple, но и ключевой риск.'",
                "question": "Какую долю выручки Apple приходится на Большой Китай (Китай, Гонконг, Тайвань)?",
                "options": ["5-8%", "10-15%", "18-22%", "35-40%"],
                "correct": 2, "xp": 185, "coins": 130, "rep": 180,
                "explanation": "Китай даёт Apple ~18-22% выручки — около $70-80 млрд в год. Это делает китайский рынок критически важным и одновременно главным геополитическим риском компании.",
            },
            {
                "id": "apple_q14",
                "title": "Buyback рекорд",
                "story": "CFO Apple: 'Мы вернули акционерам больше денег, чем любая компания в истории.'",
                "question": "Сколько денег Apple вернула акционерам через buyback и дивиденды с 2012 по 2023 год?",
                "options": ["$100 млрд", "$300 млрд", "$500 млрд", "более $700 млрд"],
                "correct": 3, "xp": 195, "coins": 135, "rep": 190,
                "explanation": "Apple вернула более $700 млрд — рекорд корпоративной истории. Это возможно благодаря огромному свободному денежному потоку ($100 млрд/год) и убеждённости менеджмента в том, что собственные акции — лучшая инвестиция.",
            },
            {
                "id": "apple_q15",
                "title": "Vision Pro",
                "story": "На WWDC 2023 Тим Кук представляет устройство нового поколения...",
                "question": "Как Apple назвала свою гарнитуру смешанной реальности, представленную в 2023 году?",
                "options": ["Apple AR", "Apple Vision", "Apple Vision Pro", "Apple Reality"],
                "correct": 2, "xp": 160, "coins": 110, "rep": 160,
                "explanation": "Apple Vision Pro — гарнитура смешанной реальности за $3 499, представленная на WWDC в июне 2023 года. Apple позиционирует её как 'пространственный компьютер', открывающий новую эру после iPhone.",
            },
        ],
    },
    "tesla": {
        "name": "TESLA-ЗАВОД",
        "emoji": "🚗",
        "sector": "Электромобили (США)",
        "description": (
            "Крупнейший производитель электромобилей в мире.\n"
            "Основана в 2003 году, Илон Маск — CEO с 2008 года.\n"
            "В 2023 году доставлено <b>1,81 млн автомобилей</b>."
        ),
        "income_per_hour": 18,
        "rep_rank": ["Покупатель", "Фанат", "Тесловод", "Инсайдер", "Визионер"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 22,
        "quests": [
            {
                "id": "tesla_q1",
                "title": "Основание Tesla",
                "story": "В музее TESLA-ЗАВОДА — фото основателей. Маска среди них нет...",
                "question": "Кто основал Tesla Motors в 2003 году?",
                "options": [
                    "Илон Маск и Питер Тиль",
                    "Мартин Эберхард и Марк Тарпеннинг",
                    "Джефф Безос и Илон Маск",
                    "Илон Маск и JB Страубел",
                ],
                "correct": 1, "xp": 180, "coins": 125, "rep": 175,
                "explanation": "Tesla основали Мартин Эберхард и Марк Тарпеннинг в 2003 году. Илон Маск присоединился как инвестор и председатель совета директоров в 2004 году, а CEO стал в 2008 году после вытеснения Эберхарда.",
            },
            {
                "id": "tesla_q2",
                "title": "Первая Гигафабрика",
                "story": "Рабочий TESLA-ЗАВОДА показывает карту: 'Здесь всё началось — первая Гига.'",
                "question": "Где расположена первая Гигафабрика Tesla (Gigafactory 1)?",
                "options": ["Техас, США", "Неваде, США", "Калифорния, США", "Шанхай, Китай"],
                "correct": 1, "xp": 160, "coins": 110, "rep": 160,
                "explanation": "Gigafactory 1 расположена в Спаркс, Невада, и открылась в 2016 году. Она производит аккумуляторные ячейки и пакеты для Tesla и Powerwall. Позже появились Gigafactory в Шанхае, Берлине и Техасе.",
            },
            {
                "id": "tesla_q3",
                "title": "Model S — прорыв",
                "story": "Аналитик вспоминает: 'До Model S все думали, что электромобили — это для бедных или для чудаков.'",
                "question": "В каком году Tesla выпустила Model S — первый премиальный электроседан?",
                "options": ["2009", "2010", "2012", "2014"],
                "correct": 2, "xp": 150, "coins": 100, "rep": 150,
                "explanation": "Model S вышла в июне 2012 года и получила оценку Consumer Reports 99/100 — рекорд за всю историю издания. Это доказало, что электромобиль может быть лучшим автомобилем вообще, а не просто экологичной альтернативой.",
            },
            {
                "id": "tesla_q4",
                "title": "Рентабельность Tesla",
                "story": "Критик: 'Tesla переоценена! Ford и GM прибыльнее по марже!' Аналитик возражает...",
                "question": "Что отличает финансовую модель Tesla от традиционных автопроизводителей?",
                "options": [
                    "Tesla убыточна и живёт на субсидии",
                    "Маржа Tesla на автомобили ниже, но компания зарабатывает на продаже углеродных кредитов и энергетике",
                    "Tesla не производит автомобили — только продаёт технологии",
                    "Маржа Tesla выше из-за прямых продаж без дилеров и программного обеспечения (FSD)",
                ],
                "correct": 3, "xp": 200, "coins": 140, "rep": 195,
                "explanation": "Tesla продаёт напрямую (без дилеров) и зарабатывает на программном обеспечении FSD ($12 000 единоразово или подписка). Это ближе к tech-компании, чем к автопроизводителю. Плюс энергетический бизнес (Powerwall, Solar Roof).",
            },
            {
                "id": "tesla_q5",
                "title": "Доставки 2023",
                "story": "Таблица рекордов на стене TESLA-ЗАВОДА: каждый год — новый рекорд доставок...",
                "question": "Сколько автомобилей Tesla доставила в 2023 году?",
                "options": ["850 000", "1,2 млн", "1,81 млн", "2,4 млн"],
                "correct": 2, "xp": 165, "coins": 115, "rep": 165,
                "explanation": "В 2023 году Tesla доставила 1,81 млн автомобилей — рекорд компании. Это рост 38% год к году. Tesla занимает около 18% мирового рынка электромобилей, хотя конкуренция со стороны BYD и китайских брендов усиливается.",
            },
            {
                "id": "tesla_q6",
                "title": "P/E Tesla",
                "story": "На инвест-форуме спорят: одни называют Tesla пузырём, другие — самой недооценённой tech-компанией.",
                "question": "Почему Tesla торгуется с P/E, типичным для tech-компаний, а не автопроизводителей?",
                "options": [
                    "Инвесторы верят в роботакси (Cybercab) и автономное вождение (FSD) как будущий источник прибыли",
                    "Tesla единственная прибыльная компания на рынке EV",
                    "Маск лично гарантирует доходность акционерам",
                    "Tesla получает государственные субсидии, не доступные конкурентам",
                ],
                "correct": 0, "xp": 195, "coins": 135, "rep": 190,
                "explanation": "Tesla оценивается рынком как AI/tech-компания будущего: роботакси Cybercab, FSD как подписка, энергетика, Optimus-роботы. Если хотя бы одно из этих направлений выстрелит — оценка оправдана. Это ставка на Маска как визионера.",
            },
            {
                "id": "tesla_q7",
                "title": "Supercharger сеть",
                "story": "Водитель Tesla на трассе: 'Зарядился за 20 минут и поехал дальше. Другие бренды нервно смотрят.'",
                "question": "Что такое Supercharger и почему это конкурентное преимущество Tesla?",
                "options": [
                    "Турбо-двигатель Tesla с ускорением 0-100 за 2 секунды",
                    "Собственная сеть быстрых зарядных станций, недоступная конкурентам (до 2023 года)",
                    "Программа лояльности для владельцев Tesla",
                    "Система рекуперативного торможения Tesla",
                ],
                "correct": 1, "xp": 155, "coins": 105, "rep": 158,
                "explanation": "Supercharger — сеть из 50 000+ быстрых зарядных станций Tesla по всему миру. До 2023 года она была закрыта для других EV — мощное конкурентное преимущество. В 2023-2024 Ford, GM и другие перешли на разъём Tesla (NACS), открыв доступ.",
            },
            {
                "id": "tesla_q8",
                "title": "Autopilot vs FSD",
                "story": "Регулятор проверяет документы Tesla: 'Как называется ваша система автопилота?'",
                "question": "В чём разница между Autopilot и Full Self-Driving (FSD) у Tesla?",
                "options": [
                    "Autopilot — для шоссе, FSD — полностью автономное вождение без водителя",
                    "Autopilot — базовая система помощи (ACC + удержание полосы), FSD — расширенный пакет с распознаванием знаков и светофоров, требует внимания водителя",
                    "Autopilot отменён, FSD — единственная система Tesla",
                    "Разницы нет — это маркетинговые названия одной технологии",
                ],
                "correct": 1, "xp": 190, "coins": 133, "rep": 185,
                "explanation": "Autopilot — базовый ADAS (адаптивный круиз-контроль + удержание полосы), входит в стандарт. FSD — расширенный платный пакет ($12 000 или подписка), добавляет автомаршруты, светофоры, автопарковку. Оба требуют внимания водителя — название FSD вводит в заблуждение регуляторов.",
            },
            {
                "id": "tesla_q9",
                "title": "Cybertruck",
                "story": "Хаймер разбивает стекло Cybertruck на презентации. Маск в шоке...",
                "question": "В каком году Tesla начала коммерческие поставки Cybertruck?",
                "options": ["2021", "2022", "2023", "2024"],
                "correct": 2, "xp": 145, "coins": 98, "rep": 148,
                "explanation": "Cybertruck был представлен в ноябре 2019 года, но поставки начались только в ноябре 2023 — с опозданием на 2 года. Нержавеющий кузов и угловатый дизайн стали культурным явлением ещё до выхода.",
            },
            {
                "id": "tesla_q10",
                "title": "BYD vs Tesla",
                "story": "Заголовок газеты: 'BYD обогнал Tesla по продажам!' Аналитик объясняет нюанс...",
                "question": "Чем отличается сравнение BYD и Tesla по 'продажам'?",
                "options": [
                    "BYD продаёт больше чисто электрических авто, чем Tesla",
                    "BYD считает продажи включая гибриды (PHEV), Tesla — только чисто электрические (BEV)",
                    "Данные BYD недостоверны — реальные продажи ниже",
                    "Tesla не продаёт автомобили в Китае, поэтому BYD обогнал",
                ],
                "correct": 1, "xp": 185, "coins": 130, "rep": 180,
                "explanation": "BYD включает в 'электромобили' плагин-гибриды (PHEV), Tesla считает только BEV. По чисто электрическим авто в 2023 году Tesla и BYD практически равны. Это принципиальное различие в методологии подсчёта.",
            },
            {
                "id": "tesla_q11",
                "title": "Маск и Twitter/X",
                "story": "Акции Tesla падают на новостях: Маск занят другим проектом...",
                "question": "Как покупка Twitter (X) Маском в 2022 году повлияла на акции Tesla?",
                "options": [
                    "Акции выросли — инвесторы обрадовались новому проекту",
                    "Акции упали — инвесторы беспокоились о distraction Маска и продаже им акций Tesla для финансирования сделки",
                    "Никак — Twitter не связан с Tesla",
                    "Акции выросли из-за рекламы Tesla в Twitter",
                ],
                "correct": 1, "xp": 175, "coins": 120, "rep": 170,
                "explanation": "Маск продал акции Tesla на ~$40 млрд для финансирования покупки Twitter за $44 млрд. Это давило на котировки Tesla. Акции упали с $400 до $100 в 2022 году — один из крупнейших падений для компании такого масштаба.",
            },
            {
                "id": "tesla_q12",
                "title": "Optimus Robot",
                "story": "На Tesla AI Day Маск выводит на сцену человекоподобного робота...",
                "question": "Как называется человекоподобный робот Tesla, анонсированный в 2021 году?",
                "options": ["Tesla Bot", "Optimus", "Atlas Tesla", "RoboTesla"],
                "correct": 1, "xp": 150, "coins": 100, "rep": 152,
                "explanation": "Optimus (Tesla Bot) — человекоподобный робот, анонсированный в августе 2021 года. Маск называет его потенциально самым важным продуктом Tesla — больше, чем сам автомобиль. К 2025 году планируется промышленное применение на заводах.",
            },
            {
                "id": "tesla_q13",
                "title": "Энергетический бизнес",
                "story": "Аналитик: 'Рынок игнорирует энергетику Tesla — а зря.'",
                "question": "Какие энергетические продукты производит Tesla помимо автомобилей?",
                "options": [
                    "Только зарядные станции Supercharger",
                    "Powerwall (домашний аккумулятор), Megapack (промышленный), Solar Roof (солнечные панели)",
                    "Атомные реакторы малой мощности",
                    "Ветрогенераторы и водородные элементы",
                ],
                "correct": 1, "xp": 180, "coins": 125, "rep": 178,
                "explanation": "Tesla Energy — второй бизнес компании: Powerwall для дома, Megapack для сетей ($10M+ за установку), Solar Roof. В 2023 году выручка Tesla Energy выросла на 54%. Маск считает энергетику потенциально крупнее авто-бизнеса.",
            },
            {
                "id": "tesla_q14",
                "title": "Cybercab — роботакси",
                "story": "На презентации в Голливуде Маск показывает Cybercab без руля и педалей...",
                "question": "Что такое Tesla Cybercab и когда он анонсирован?",
                "options": [
                    "Электрический пикап — конкурент Cybertruck",
                    "Автономное роботакси без руля и педалей, анонсированное в октябре 2024 года",
                    "Сервис каршеринга на базе обычных Tesla",
                    "Электрический мотоцикл Tesla",
                ],
                "correct": 1, "xp": 170, "coins": 118, "rep": 168,
                "explanation": "Cybercab — автономное роботакси Tesla без руля и педалей, представленное в октябре 2024 года. Маск обещает запустить производство в 2026 году по цене менее $30 000. Успех Cybercab — главный сценарий «быков» по акциям Tesla.",
            },
            {
                "id": "tesla_q15",
                "title": "Ценовые войны",
                "story": "Конкуренты шокированы: Tesla снова снизила цены. Акции производителей EV летят вниз...",
                "question": "Почему Tesla в 2023 году агрессивно снижала цены на свои автомобили?",
                "options": [
                    "Tesla испытывала финансовые трудности и распродавала запасы",
                    "Для стимулирования спроса в условиях усиливающейся конкуренции и использования масштаба производства",
                    "По требованию правительства США для субсидирования EV",
                    "Из-за падения цен на литий и кобальт",
                ],
                "correct": 1, "xp": 185, "coins": 130, "rep": 182,
                "explanation": "Tesla сознательно снизила цены на 10-25%, используя конкурентное преимущество — самые низкие производственные затраты среди EV ($36 000 на Model 3). Это убивает маржу конкурентов и увеличивает долю рынка. Классическая стратегия технологического доминирования.",
            },
        ],
    },
    "amazon": {
        "name": "AMAZON-ПРАЙМ",
        "emoji": "📦",
        "sector": "E-commerce и облако (США)",
        "description": (
            "Крупнейший e-commerce и облачный провайдер в мире.\n"
            "Основана в 1994 году Джеффом Безосом как онлайн-магазин книг.\n"
            "AWS генерирует <b>более 60% операционной прибыли</b> Amazon."
        ),
        "income_per_hour": 20,
        "rep_rank": ["Клиент", "Прайм-член", "Продавец", "Партнёр", "Визионер"],
        "rep_thresholds": [0, 500, 1500, 3000, 6000],
        "min_level": 25,
        "quests": [
            {
                "id": "amazon_q1",
                "title": "Откуда начался Amazon",
                "story": "Экскурсия по AMAZON-ПРАЙМ. Гид показывает фото гаража в Белвью, Вашингтон: 'Здесь всё началось в 1994 году.'",
                "question": "Что продавал Amazon в самом начале своей деятельности?",
                "options": ["Электронику", "Одежду", "Книги", "Продукты питания"],
                "correct": 2, "xp": 130, "coins": 85, "rep": 133,
                "explanation": "Amazon начинал как онлайн-магазин книг в 1994 году. Безос выбрал книги за огромный каталог и стандартизированный товар. За первый месяц Amazon получил заказы из всех 50 штатов США и 45 стран. 'Магазин всего' появился позже.",
            },
            {
                "id": "amazon_q2",
                "title": "AWS — главный актив",
                "story": "CFO Amazon на квартальном звонке: 'Наш ритейл — это маркетинг. Деньги здесь.'",
                "question": "Какая часть Amazon генерирует большую часть операционной прибыли компании?",
                "options": ["Amazon.com (ритейл)", "Amazon Prime подписки", "AWS (облачные сервисы)", "Amazon Advertising"],
                "correct": 2, "xp": 185, "coins": 130, "rep": 180,
                "explanation": "AWS (Amazon Web Services) генерирует 60%+ операционной прибыли Amazon при ~17% выручки. Ритейл работает на минимальной марже. Amazon Prime и реклама — растущие высокомаржинальные сегменты. Без AWS Amazon мог бы быть убыточным.",
            },
            {
                "id": "amazon_q3",
                "title": "AWS запуск",
                "story": "Инженер AWS вспоминает: 'Когда мы запустились, конкуренты смеялись. Потом испугались.'",
                "question": "В каком году Amazon запустила AWS — первый в мире публичный облачный сервис?",
                "options": ["2002", "2006", "2010", "2013"],
                "correct": 1, "xp": 170, "coins": 118, "rep": 168,
                "explanation": "AWS запустился в 2006 году с S3 (хранилище) и EC2 (вычисления). Amazon создал AWS для внутренних нужд, затем монетизировал как сервис. Это дало 5-летнюю фору перед Azure (2010) и Google Cloud (2011).",
            },
            {
                "id": "amazon_q4",
                "title": "Amazon Prime",
                "story": "Маркетолог Amazon объясняет: 'Prime — это не просто доставка. Это лояльность.'",
                "question": "Что входит в Amazon Prime (США) помимо бесплатной доставки?",
                "options": [
                    "Только ускоренная доставка",
                    "Доставка + Prime Video + Prime Music + Prime Reading + эксклюзивные скидки",
                    "Доставка + Amazon Fresh + неограниченное хранение фото",
                    "Только Prime Video и доставка",
                ],
                "correct": 1, "xp": 165, "coins": 113, "rep": 163,
                "explanation": "Amazon Prime — 'бандл' из 20+ сервисов: доставка за 2 дня, Prime Video, Prime Music, Reading, Gaming (Luna), эксклюзивные распродажи. Это genius: клиент платит $140/год и вынужден покупать у Amazon, чтобы 'окупить' подписку.",
            },
            {
                "id": "amazon_q5",
                "title": "Alexa и Echo",
                "story": "Умная колонка в холле AMAZON-ПРАЙМ: 'Алекса, какова прибыль Amazon?'",
                "question": "Как называется голосовой ассистент Amazon и первое устройство, где он появился?",
                "options": ["Siri, HomePod", "Alexa, Amazon Echo", "Cortana, Amazon Tap", "Google, Amazon Fire"],
                "correct": 1, "xp": 145, "coins": 97, "rep": 148,
                "explanation": "Alexa и Echo были представлены в ноябре 2014 года — за несколько лет до Google Home (2016) и Apple HomePod (2018). Amazon захватил рынок умных колонок первым. Echo создал новую категорию устройств и экосистему умного дома.",
            },
            {
                "id": "amazon_q6",
                "title": "Облачный рынок",
                "story": "Аналитик рисует пирог: 'Вот облачный рынок. AWS, Azure, Google Cloud — и все остальные.'",
                "question": "Какую долю мирового рынка облачных услуг занимает AWS (2023)?",
                "options": ["15-17%", "25-28%", "31-33%", "45-50%"],
                "correct": 2, "xp": 180, "coins": 125, "rep": 175,
                "explanation": "AWS занимает ~31-33% глобального облачного рынка (Synergy Research, 2023). Microsoft Azure — ~23%, Google Cloud — ~11%. AWS лидирует, несмотря на агрессивную экспансию конкурентов. Преимущество: экосистема из 200+ сервисов и опыт с 2006 года.",
            },
            {
                "id": "amazon_q7",
                "title": "Whole Foods",
                "story": "Шок в ритейле: Amazon покупает продуктовую сеть за $13,7 млрд. Акции Walmart падают.",
                "question": "Какую продуктовую сеть Amazon купил в 2017 году за $13,7 млрд?",
                "options": ["Trader Joe's", "Kroger", "Whole Foods Market", "Costco"],
                "correct": 2, "xp": 155, "coins": 105, "rep": 155,
                "explanation": "Amazon купил Whole Foods Market в 2017 году — крупнейшую покупку в истории компании. Цель: физические магазины как пункты выдачи + Premium-аудитория + тест офлайн-ритейла. После сделки акции Walmart и Kroger упали — рынок испугался экспансии Amazon.",
            },
            {
                "id": "amazon_q8",
                "title": "Дрон-доставка",
                "story": "Инженер Amazon демонстрирует прототип: 'Через 5 лет каждый заказ прилетит к тебе сам.'",
                "question": "Как называется проект Amazon по доставке посылок беспилотными дронами?",
                "options": ["Amazon Sky", "Prime Air", "Amazon Drone", "FlyAmazon"],
                "correct": 1, "xp": 150, "coins": 100, "rep": 152,
                "explanation": "Amazon Prime Air — проект автономной доставки дронами, объявленный в 2013 году. Первые коммерческие доставки в США начались в 2022 году. Цель: доставка за 30 минут для посылок до 2,2 кг. Конкуренты: Wing (Google) и Zipline.",
            },
            {
                "id": "amazon_q9",
                "title": "Безос и космос",
                "story": "Безос покидает пост CEO Amazon. Куда он направляет свою энергию?",
                "question": "Какую космическую компанию основал Джефф Безос?",
                "options": ["SpaceX", "Virgin Galactic", "Blue Origin", "Axiom Space"],
                "correct": 2, "xp": 145, "coins": 97, "rep": 148,
                "explanation": "Blue Origin основана Безосом в 2000 году — ещё до того, как SpaceX появился. Ракета New Shepard совершает суборбитальные туристические полёты. Новая Гленн — тяжёлая ракета-конкурент Falcon 9. Безос покинул пост CEO Amazon в 2021 году, чтобы сосредоточиться на Blue Origin.",
            },
            {
                "id": "amazon_q10",
                "title": "Kindle и e-book революция",
                "story": "Издатели паникуют: 'Amazon убивает книжную индустрию!'",
                "question": "В каком году Amazon представил Kindle — ридер для электронных книг?",
                "options": ["2005", "2007", "2009", "2011"],
                "correct": 1, "xp": 140, "coins": 93, "rep": 143,
                "explanation": "Kindle был представлен 19 ноября 2007 года и распродан за 5,5 часов. Amazon создал устройство, чтобы доминировать в новом рынке электронных книг. Сейчас Amazon контролирует ~80% рынка e-book в США — пример классической вертикальной интеграции.",
            },
            {
                "id": "amazon_q11",
                "title": "Amazon Advertising",
                "story": "Рекламодатель: 'Google и Facebook смотрели на нас как на угрозу. И правильно делали.'",
                "question": "Почему Amazon Advertising стала серьёзной угрозой для Google и Meta в рекламе?",
                "options": [
                    "Amazon предлагает рекламу дешевле",
                    "Реклама Amazon таргетирует покупателей с намерением купить — самая ценная аудитория",
                    "Amazon запрещает рекламу конкурентов на своей платформе",
                    "Amazon интегрировал Alexa в рекламные кампании",
                ],
                "correct": 1, "xp": 190, "coins": 133, "rep": 185,
                "explanation": "Реклама Amazon уникальна: пользователи уже находятся в режиме покупки. Это 'bottom of funnel' — самые ценные покупатели. В 2023 году Amazon Advertising заработала $47 млрд — третий по размеру рекламный бизнес в мире после Google и Meta.",
            },
            {
                "id": "amazon_q12",
                "title": "Flywheel Безоса",
                "story": "На доске в переговорной — знаменитая салфетка Безоса с нарисованной петлёй...",
                "question": "Что такое 'Amazon Flywheel' (маховик Безоса)?",
                "options": [
                    "Алгоритм рекомендаций Amazon",
                    "Самоусиливающийся цикл: больше выбор → больше клиентов → больше продавцов → ниже цены → больше клиентов",
                    "Стратегия агрессивных поглощений конкурентов",
                    "Система логистики Amazon с круговыми маршрутами",
                ],
                "correct": 1, "xp": 200, "coins": 140, "rep": 195,
                "explanation": "Flywheel — стратегическая концепция Безоса 2001 года: больше товаров → лучше для покупателей → больше трафик → больше продавцы хотят быть на Amazon → больше товаров. Этот самоусиливающийся цикл — фундамент доминирования Amazon в e-commerce.",
            },
            {
                "id": "amazon_q13",
                "title": "Amazon Go",
                "story": "Ты входишь в магазин, берёшь товары и выходишь. Касса не нужна.",
                "question": "Как называется концепция магазинов Amazon без касс и очередей?",
                "options": ["Amazon Fresh", "Amazon Go", "Amazon Smart Store", "Amazon Checkout"],
                "correct": 1, "xp": 155, "coins": 105, "rep": 158,
                "explanation": "Amazon Go открылся в 2018 году в Сиэтле. Технология 'Just Walk Out': камеры и датчики отслеживают товары, оплата автоматическая через приложение. Amazon лицензирует эту технологию другим ритейлерам — новый B2B бизнес.",
            },
            {
                "id": "amazon_q14",
                "title": "Инвестиции в Anthropic",
                "story": "Заголовок: 'Amazon вкладывает $4 млрд в AI-стартап.' Рынок в шоке от суммы.",
                "question": "В какую AI-компанию Amazon инвестировал до $4 млрд в 2023 году?",
                "options": ["OpenAI", "Cohere", "Anthropic", "Mistral AI"],
                "correct": 2, "xp": 185, "coins": 130, "rep": 182,
                "explanation": "В 2023-2024 году Amazon инвестировал до $4 млрд в Anthropic — создателя Claude. Это стратегическое партнёрство: Anthropic использует AWS как основную облачную платформу, а Amazon интегрирует Claude в AWS Bedrock. Ответ на инвестиции Microsoft в OpenAI ($13 млрд).",
            },
            {
                "id": "amazon_q15",
                "title": "День рождения Prime Day",
                "story": "Аналитик: 'Amazon создал праздник из воздуха и зарабатывает на нём миллиарды.'",
                "question": "Что такое Amazon Prime Day и когда он впервые прошёл?",
                "options": [
                    "Ежегодный День акционеров Amazon, с 2010 года",
                    "Глобальная распродажа только для Prime-членов, впервые в июле 2015 года",
                    "День рождения компании Amazon, отмечается с 1994 года",
                    "Ежеквартальная распродажа для всех покупателей",
                ],
                "correct": 1, "xp": 160, "coins": 110, "rep": 162,
                "explanation": "Prime Day впервые прошёл в июле 2015 года к 20-летию Amazon. Это искусственно созданный 'праздник покупок' только для Prime-членов. В 2023 году Prime Day принёс $12,9 млрд за 2 дня — обогнав Black Friday и Cyber Monday. Конкуренты скопировали формат.",
            },
        ],
    },
}

_HOWTOPLAY_TEXT = (
    "📖 <b>КАК ИГРАТЬ — ПОЛНЫЙ ГАЙД</b>\n\n"

    "🎯 <b>Цель игры</b>\n"
    "Стать легендой фондового рынка, прокачивая знания об инвестициях и продажах через квесты, дуэли и командные задания.\n\n"

    "💰 <b>ИнвестРубли (ИР)</b>\n"
    "Внутренняя валюта игры:\n"
    "• Зарабатываешь за правильные ответы на квесты\n"
    "• Тратишь в 🛒 Магазине на подсказки и XP-бустеры\n"
    "• Пассивно накапливаются: за каждый пройденный квест ты получаешь акцию компании, которая генерирует ИР/час\n\n"

    "⭐ <b>XP и уровни</b>\n"
    "Каждый правильный ответ даёт XP. Уровень растёт автоматически — новые уровни открывают закрытые локации и возможности.\n\n"

    "🚀 <b>С чего начать</b>\n"
    "1. 🗺️ <b>Карта локаций</b> — выбери компанию (Газпром, Сбер, Лукойл…) и начни проходить квесты\n"
    "2. После каждого правильного ответа получаешь акцию → она генерирует пассивный доход ИР/час\n"
    "3. 💼 <b>Портфель</b> — смотри свои акции и забирай накопленный доход\n"
    "4. 🛒 <b>Магазин</b> — купи подсказку (убирает 1 неверный ответ) или XP-буст (×2 XP за квест)\n"
    "5. 📅 <b>Задания дня</b> — выполняй и получай бонусы\n\n"

    "🎮 <b>Все возможности</b>\n"
    "• 🎭 <b>Сценарии продаж</b> — ситуационные задачи: выбери правильную тактику продаж\n"
    "• ⚡ <b>Легендарный режим</b> — 2× награды, но штраф XP/ИР за ошибку\n"
    "• 🌍 <b>Мировая карта</b> — Apple, Tesla, Amazon (открывается с уровня 20)\n"
    "• 🏰 <b>Гильдии</b> — создай команду и соревнуйся с другими отделами\n"
    "• ⚔️ <b>Дуэль</b> — PvP батл на 5 вопросов с коллегой\n"
    "• 👨‍🏫 <b>Наставник</b> — обучай коллегу и получай 10% его XP\n"
    "• 🤝 <b>Совместный квест</b> — ответь на один вопрос вместе с партнёром за 1.5× награду\n\n"

    "💡 <b>Совет новичку</b>\n"
    "Начни с Газпрома или Сбера — там самые доступные вопросы. Копи ИР, купи в магазине подсказки, потом иди в Легендарный режим за двойными наградами!"
)


# ── Keyboard helpers ───────────────────────────────────────────────────────────

def _game_main_kb() -> object:
    b = InlineKeyboardBuilder()
    b.button(text="📖 Как играть",        callback_data="game:howtoplay")
    b.button(text="🗺️ Карта локаций",    callback_data="game:map")
    b.button(text="💼 Портфель",          callback_data="game:portfolio")
    b.button(text="📊 Биржа",             callback_data="game:exchange")
    b.button(text="🛒 Магазин",           callback_data="game:shop")
    b.button(text="📅 Задания дня",       callback_data="game:daily")
    b.button(text="🏆 Рейтинг",           callback_data="game:leaderboard")
    b.button(text="🎭 Сценарии продаж",   callback_data="game:scenarios")
    b.button(text="🏅 Достижения",        callback_data="game:achievements")
    b.button(text="👤 Профиль",           callback_data="game:profile")
    b.button(text="⚡ Легендарный режим", callback_data="game:legendary")
    b.button(text="🏰 Гильдия",           callback_data="game:guild")
    b.button(text="⚔️ Дуэль",             callback_data="game:duel")
    b.button(text="👨‍🏫 Наставник",         callback_data="game:mentor")
    b.button(text="🤝 Совместный квест",   callback_data="game:coop")
    b.button(text="◀️ Назад в меню",      callback_data="back_to_menu")
    b.adjust(1, 2, 2, 2, 2, 2, 2, 2, 1)
    return b.as_markup()


def _location_kb(loc_id: str, quests: list, completed: set) -> object:
    b = InlineKeyboardBuilder()
    for q in quests:
        done = q["id"] in completed
        b.button(
            text=f"{'✅' if done else '📋'} {q['title']}",
            callback_data=f"game:quest:{loc_id}:{q['id']}",
        )
    b.button(text="◀️ Назад к карте", callback_data="game:map")
    b.adjust(1)
    return b.as_markup()


_NUM = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]


def _options_text(options: list, correct: int, answered: int | None, eliminated: int | None) -> str:
    """Renders answer options as readable text lines for the message body."""
    lines = []
    for i, opt in enumerate(options):
        if answered is None:
            prefix = "🚫" if i == eliminated else _NUM[i]
        else:
            if i == correct:
                prefix = "✅"
            elif i == answered:
                prefix = "❌"
            else:
                prefix = _NUM[i]
        lines.append(f"{prefix} {html.escape(opt)}")
    return "\n".join(lines)


def _quest_options_kb(
    loc_id: str,
    quest_id: str,
    options: list,
    correct: int,
    answered: int | None,
    eliminated: int | None = None,
    legendary: bool = False,
) -> object:
    b = InlineKeyboardBuilder()
    if answered is None:
        for i in range(len(options)):
            if i == eliminated:
                b.button(text="🚫", callback_data="game:noop")
            else:
                b.button(text=_NUM[i], callback_data=f"game:answer:{loc_id}:{quest_id}:{i}")
        b.adjust(len(options))
    else:
        continue_cb = f"game:loc:{loc_id}" if legendary else f"game:location:{loc_id}"
        b.button(text="▶️ Продолжить", callback_data=continue_cb)
        b.adjust(1)
    return b.as_markup()


def _get_rank(loc: dict, rep: int) -> str:
    rank = loc["rep_rank"][0]
    for i, thresh in enumerate(loc["rep_thresholds"]):
        if rep >= thresh:
            rank = loc["rep_rank"][i]
    return rank


def _calc_pending(last_collected: str | None, income_per_hour: int) -> int:
    if not last_collected or income_per_hour == 0:
        return 0
    try:
        last = datetime.fromisoformat(last_collected)
        hours = min((datetime.utcnow() - last).total_seconds() / 3600, 12)
        return int(hours * income_per_hour)
    except Exception:
        return 0


def _pick_eliminated(options: list, correct: int) -> int:
    wrong = [i for i in range(len(options)) if i != correct]
    return wrong[-1]


def _shuffle_quest_options(quest: dict) -> dict:
    """Returns a shallow copy of quest with options randomly shuffled and correct index updated."""
    options = quest["options"][:]
    correct_text = options[quest["correct"]]
    random.shuffle(options)
    return {**quest, "options": options, "correct": options.index(correct_text)}


# ── Entry point ────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:open")
async def game_open(callback: CallbackQuery, state: FSMContext):

    await state.clear()
    player = await game_get_or_create_player(callback.from_user.id)

    if not player.get("onboarded", 1):
        await game_set_onboarded(callback.from_user.id)
        b = InlineKeyboardBuilder()
        b.button(text="🚀 Начать играть!", callback_data="game:open")
        b.adjust(1)
        await callback.message.edit_text(_HOWTOPLAY_TEXT, parse_mode="HTML", reply_markup=b.as_markup())
        await callback.answer()
        return

    streak = await game_update_streak(callback.from_user.id)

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
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_game_main_kb())
    await callback.answer()


# ── Как играть и info-страницы ────────────────────────────────────────────────

@router.callback_query(F.data == "game:howtoplay")
async def game_howtoplay(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="🚀 Начать играть!", callback_data="game:open")
    b.adjust(1)
    await callback.message.edit_text(_HOWTOPLAY_TEXT, parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data == "game:info:legendary")
async def game_info_legendary(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="⚡ Войти в Легендарный режим", callback_data="game:legendary_confirm")
    b.button(text="◀️ Назад", callback_data="game:legendary")
    b.adjust(1)
    await callback.message.edit_text(
        "⚡ <b>ЛЕГЕНДАРНЫЙ РЕЖИМ — ПОДРОБНЕЕ</b>\n\n"
        "Режим для тех, кто знает материал и хочет максимальной отдачи.\n\n"
        "✅ <b>Правильный ответ:</b> 2× XP и 2× ИР вместо обычных\n"
        "❌ <b>Неправильный ответ:</b> штраф 50% XP и 50% ИР от награды этого квеста\n"
        "🚫 <b>Подсказки:</b> недоступны — никаких подсказок\n"
        "🛡️ <b>Защита:</b> XP и ИР не упадут ниже 0\n\n"
        "Режим применяется ко всем локациям, включая 🌍 Мировую карту.\n\n"
        "💡 <b>Тактика:</b> сначала пройди квест в обычном режиме, запомни ответ — потом иди в Легендарный за двойной наградой!",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:info:duel")
async def game_info_duel(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="⚔️ Создать дуэль", callback_data="game:duel_create")
    b.button(text="◀️ Назад", callback_data="game:duel")
    b.adjust(1)
    await callback.message.edit_text(
        "⚔️ <b>ДУЭЛЬ — КАК ЭТО РАБОТАЕТ</b>\n\n"
        "<b>Шаг 1.</b> Ты отвечаешь на 5 вопросов по инвестициям прямо сейчас.\n"
        "<b>Шаг 2.</b> Получаешь персональную ссылку-вызов — отправь её коллеге.\n"
        "<b>Шаг 3.</b> Коллега переходит по ссылке и отвечает на те же 5 вопросов.\n"
        "<b>Шаг 4.</b> Когда оба ответят — система объявляет победителя.\n\n"
        "🏆 <b>Победитель</b> (больше правильных): +500 XP, +300 ИР\n"
        "🤝 <b>Ничья</b>: оба получают +150 XP\n\n"
        "❗ Вопросы случайные, у каждого свой порядок вариантов — честный батл на знания!\n\n"
        "Коллега должен перейти по ссылке через Telegram-бота, иначе дуэль останется незавершённой.",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:info:guild")
async def game_info_guild(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад к гильдии", callback_data="game:guild")
    b.adjust(1)
    await callback.message.edit_text(
        "🏰 <b>ГИЛЬДИИ — КАК ЭТО РАБОТАЕТ</b>\n\n"
        "Гильдия — это команда игроков, которые соревнуются вместе.\n\n"
        "📌 <b>Как вступить:</b>\n"
        "• Создай свою гильдию — придумай название и выбери эмодзи\n"
        "• Или вступи по числовому коду от товарища\n\n"
        "🎁 <b>Что даёт гильдия:</b>\n"
        "• Видишь прогресс коллег внутри гильдии (уровень, XP)\n"
        "• Общий рейтинг гильдий — суммарный XP всех участников\n"
        "• Соревнование с другими командами/отделами\n\n"
        "🔑 <b>Как пригласить коллегу:</b>\n"
        "• Зайди в Гильдию → кнопка Пригласить\n"
        "• Скопируй числовой код и отправь товарищу\n"
        "• Товарищ: Гильдия → Вступить по коду → вводит код\n\n"
        "В гильдии может быть любое количество участников. Покинуть гильдию можно в любой момент.",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:info:mentor")
async def game_info_mentor(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад к наставничеству", callback_data="game:mentor")
    b.adjust(1)
    await callback.message.edit_text(
        "👨‍🏫 <b>НАСТАВНИЧЕСТВО — КАК ЭТО РАБОТАЕТ</b>\n\n"
        "Система позволяет обучать коллег и зарабатывать на их успехах.\n\n"
        "🎓 <b>Как стать наставником:</b>\n"
        "• Открой меню Наставник\n"
        "• Скопируй свою ссылку-приглашение\n"
        "• Отправь её коллеге — когда он перейдёт, станет твоим учеником\n\n"
        "💰 <b>Что получает ментор:</b>\n"
        "• +10% XP каждый раз, когда ученик даёт правильный ответ на квест\n"
        "• Бонус начисляется автоматически, без каких-либо действий с твоей стороны\n"
        "• У тебя может быть несколько учеников — бонусы суммируются\n\n"
        "🧑‍🎓 <b>Что получает ученик:</b>\n"
        "• Наставник видит твой прогресс и уровень\n"
        "• Мотивация и соревновательный элемент\n\n"
        "🔗 <b>Как найти наставника:</b>\n"
        "• Попроси опытного коллегу поделиться его ссылкой-наставника\n"
        "• Перейди по ней — он автоматически станет твоим ментором\n\n"
        "У каждого игрока может быть только один наставник.",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:info:coop")
async def game_info_coop(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="🤝 Создать квест", callback_data="game:coop_create")
    b.button(text="◀️ Назад", callback_data="game:coop")
    b.adjust(1)
    await callback.message.edit_text(
        "🤝 <b>СОВМЕСТНЫЙ КВЕСТ — КАК ЭТО РАБОТАЕТ</b>\n\n"
        "<b>Шаг 1.</b> Ты нажимаешь «Создать квест» — система выбирает случайный вопрос.\n"
        "<b>Шаг 2.</b> Ты отвечаешь на вопрос прямо сейчас.\n"
        "<b>Шаг 3.</b> Получаешь ссылку — отправь партнёру.\n"
        "<b>Шаг 4.</b> Партнёр переходит по ссылке и тоже отвечает на тот же вопрос.\n\n"
        "🎁 <b>Награды:</b>\n"
        "🎉 <b>Оба ответили верно:</b> каждый получает 1.5× XP и 1.5× ИР\n"
        "✅ <b>Только ты ответил верно:</b> обычная награда (×1)\n"
        "❌ <b>Ты ошибся:</b> наград нет, даже если партнёр ответил верно\n\n"
        "Один вопрос — два игрока — командный результат! Выбирайте партнёра с умом 😄",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:info:worldmap")
async def game_info_worldmap(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад к карте", callback_data="game:worldmap")
    b.adjust(1)
    await callback.message.edit_text(
        "🌍 <b>МИРОВАЯ КАРТА — ЧТО ЭТО</b>\n\n"
        "Международные компании — элита мировых рынков. Более сложные вопросы и повышенные награды.\n\n"
        "📍 <b>Доступные локации:</b>\n"
        "🍎 <b>Apple</b> (AAPL) — 15 квестов, от уровня 20\n"
        "⚡ <b>Tesla</b> (TSLA) — 15 квестов, от уровня 22\n"
        "📦 <b>Amazon</b> (AMZN) — 15 квестов, от уровня 25\n\n"
        "🧠 <b>Тематика вопросов:</b>\n"
        "• История компаний и ключевые события\n"
        "• Финансовые показатели и стратегии\n"
        "• Бизнес-модели и конкурентная среда\n\n"
        "⚙️ <b>Механика та же</b>, что и для российских компаний:\n"
        "Проходи квесты → зарабатывай XP, ИР и акции → получай пассивный доход ИР/час.\n\n"
        "💡 Мировую карту можно проходить и в Легендарном режиме — для двойных наград!",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


# ── Легендарный режим ─────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:legendary")
async def game_legendary_menu(callback: CallbackQuery, state: FSMContext):
    b = InlineKeyboardBuilder()
    b.button(text="⚡ Войти в Легендарный режим", callback_data="game:legendary_confirm")
    b.button(text="ℹ️ Подробнее о режиме", callback_data="game:info:legendary")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)
    await callback.message.edit_text(
        "⚡ <b>ЛЕГЕНДАРНЫЙ РЕЖИМ</b>\n\n"
        "🔴 <b>Внимание! Правила изменены:</b>\n\n"
        "• Подсказки <b>недоступны</b>\n"
        "• Неправильный ответ отнимает <b>50% XP и ИР</b> от награды за квест\n"
        "• XP и ИР не могут упасть ниже 0\n\n"
        "✅ Правильный ответ даёт <b>2× XP и 2× ИР</b>\n\n"
        "Готов рискнуть?",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:legendary_confirm")
async def game_legendary_confirm(callback: CallbackQuery, state: FSMContext):
    await state.update_data(legendary=True)
    b = InlineKeyboardBuilder()
    for loc_id, loc in {**LOCATIONS, **WORLD_LOCATIONS}.items():
        b.button(text=f"{loc['emoji']} {loc['name']}", callback_data=f"game:loc:{loc_id}")
    b.button(text="◀️ Назад", callback_data="game:legendary")
    b.adjust(1)
    await callback.message.edit_text(
        "⚡ <b>Легендарный режим активирован!</b>\n\nВыбери локацию:",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:loc:"))
async def game_loc_legendary(callback: CallbackQuery, state: FSMContext):

    data = await state.get_data()
    legendary = data.get("legendary", False)

    loc_id = callback.data[len("game:loc:"):]
    all_locs = {**LOCATIONS, **WORLD_LOCATIONS}
    loc = all_locs.get(loc_id)
    if not loc:
        await callback.answer("Локация не найдена", show_alert=True)
        return

    player = await game_get_or_create_player(callback.from_user.id)
    level = parse_level(player["xp"])[0]
    min_level = loc.get("min_level", 1)
    if level < min_level:
        await callback.answer(
            f"🔒 Локация откроется на уровне {min_level}. Ваш уровень: {level}.",
            show_alert=True,
        )
        return

    completed = await game_get_completed_quests(callback.from_user.id)
    loc_progress = await game_get_location_progress(callback.from_user.id)
    rep = loc_progress.get(loc_id, {}).get("reputation", 0)
    shares = loc_progress.get(loc_id, {}).get("shares", 0)
    rank = _get_rank(loc, rep)
    done_q = sum(1 for q in loc["quests"] if q["id"] in completed)

    income_line = (
        f"📈 Акций: <b>{shares}</b> · Доход: {shares * loc['income_per_hour']} ИР/час\n"
        if shares > 0 else
        f"📈 Акций: <b>0</b> · Пройди квесты — за каждый получаешь акцию!\n"
    )

    legendary_line = "⚡ <i>Легендарный режим активен</i>\n\n" if legendary else ""

    text = (
        f"{loc['emoji']} <b>{loc['name']}</b>\n"
        f"<i>{loc['sector']}</i>\n\n"
        f"{loc['description']}\n\n"
        f"🏅 Репутация: <b>{rep}</b> — {rank}\n"
        f"{income_line}"
        f"✅ Квестов пройдено: {done_q}/{len(loc['quests'])}\n\n"
        f"{legendary_line}"
        f"Выбери квест:"
    )
    # Do NOT clear state here — preserve the legendary=True flag
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_location_kb(loc_id, loc["quests"], completed))
    await callback.answer()


# ── Карта локаций ──────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:map")
async def game_map(callback: CallbackQuery, state: FSMContext):

    await state.update_data(legendary=False)

    player = await game_get_or_create_player(callback.from_user.id)
    level = parse_level(player["xp"])[0]
    completed = await game_get_completed_quests(callback.from_user.id)
    loc_progress = await game_get_location_progress(callback.from_user.id)

    lines = ["🗺️ <b>КАРТА ЛОКАЦИЙ</b>\n"]
    b = InlineKeyboardBuilder()

    for loc_id, loc in LOCATIONS.items():
        total_q = len(loc["quests"])
        done_q = sum(1 for q in loc["quests"] if q["id"] in completed)
        rep = loc_progress.get(loc_id, {}).get("reputation", 0)
        rank = _get_rank(loc, rep)
        min_level = loc.get("min_level", 1)
        locked = level < min_level
        if locked:
            lines.append(
                f"🔒 {loc['emoji']} <b>{loc['name']}</b> [{loc['sector']}]\n"
                f"   Откроется на уровне {min_level} (ваш: {level})\n"
            )
        else:
            lines.append(
                f"{loc['emoji']} <b>{loc['name']}</b> [{loc['sector']}]\n"
                f"   Квесты: {done_q}/{total_q} | Репутация: {rep} ({rank})\n"
                f"   Доход: {loc['income_per_hour']} ИР/час за акцию\n"
            )
            b.button(
                text=f"{loc['emoji']} {loc['name']} ({done_q}/{total_q})",
                callback_data=f"game:location:{loc_id}",
            )

    if FUTURE_LOCATIONS:
        lines.append("🔒 <b>Скоро (будущие локации)</b>")
        for fl in FUTURE_LOCATIONS:
            lines.append(f"{fl['emoji']} {fl['name']} [{fl['sector']}] — откроется на уровне {fl['min_level']}")

    b.button(text="🌍 Мировая карта", callback_data="game:worldmap")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


# ── Мировая карта ──────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:worldmap")
async def game_worldmap(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    player = await game_get_or_create_player(user_id)
    level = parse_level(player["xp"])[0]

    b = InlineKeyboardBuilder()
    for loc_id, loc in WORLD_LOCATIONS.items():
        if level >= loc["min_level"]:
            b.button(text=f"{loc['emoji']} {loc['name']}", callback_data=f"game:loc:{loc_id}")
        else:
            b.button(text=f"🔒 {loc['name']} (ур. {loc['min_level']}+)", callback_data="game:worldmap_locked")
    b.button(text="ℹ️ Что такое Мировая карта?", callback_data="game:info:worldmap")
    b.button(text="◀️ Назад", callback_data="game:map")
    b.adjust(1)
    await callback.message.edit_text(
        "🌍 <b>МИРОВАЯ КАРТА</b>\n\nМеждународные компании — элита мировых рынков:",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:worldmap_locked")
async def game_worldmap_locked(callback: CallbackQuery):
    await callback.answer("🔒 Повысь уровень, чтобы открыть эту локацию!", show_alert=True)


# ── Детали локации ─────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("game:location:"))
async def game_location(callback: CallbackQuery, state: FSMContext):

    await state.clear()
    loc_id = callback.data[len("game:location:"):]
    loc = LOCATIONS.get(loc_id) or WORLD_LOCATIONS.get(loc_id)
    if not loc:
        await callback.answer("Локация не найдена", show_alert=True)
        return

    player = await game_get_or_create_player(callback.from_user.id)
    level = parse_level(player["xp"])[0]
    min_level = loc.get("min_level", 1)
    if level < min_level:
        await callback.answer(
            f"🔒 Локация откроется на уровне {min_level}. Ваш уровень: {level}.",
            show_alert=True,
        )
        return

    completed = await game_get_completed_quests(callback.from_user.id)
    loc_progress = await game_get_location_progress(callback.from_user.id)
    rep = loc_progress.get(loc_id, {}).get("reputation", 0)
    shares = loc_progress.get(loc_id, {}).get("shares", 0)
    rank = _get_rank(loc, rep)
    done_q = sum(1 for q in loc["quests"] if q["id"] in completed)

    income_line = (
        f"📈 Акций: <b>{shares}</b> · Доход: {shares * loc['income_per_hour']} ИР/час\n"
        if shares > 0 else
        f"📈 Акций: <b>0</b> · Пройди квесты — за каждый получаешь акцию!\n"
    )

    text = (
        f"{loc['emoji']} <b>{loc['name']}</b>\n"
        f"<i>{loc['sector']}</i>\n\n"
        f"{loc['description']}\n\n"
        f"🏅 Репутация: <b>{rep}</b> — {rank}\n"
        f"{income_line}"
        f"✅ Квестов пройдено: {done_q}/{len(loc['quests'])}\n\n"
        f"Выбери квест:"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_location_kb(loc_id, loc["quests"], completed))
    await callback.answer()


# ── Квест ──────────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("game:quest:"))
async def game_quest(callback: CallbackQuery, state: FSMContext):

    parts = callback.data.split(":")
    loc_id, quest_id = parts[2], parts[3]
    loc = LOCATIONS.get(loc_id) or WORLD_LOCATIONS.get(loc_id)
    quest = next((q for q in loc["quests"] if q["id"] == quest_id), None) if loc else None
    if not quest:
        await callback.answer("Квест не найден", show_alert=True)
        return

    quest = _shuffle_quest_options(quest)

    completed = await game_get_completed_quests(callback.from_user.id)
    already_done = quest_id in completed

    player = await game_get_or_create_player(callback.from_user.id)
    hints = player.get("hint_charges", 0)
    boosts = player.get("xp_boost_charges", 0)

    state_data = await state.get_data()
    legendary = state_data.get("legendary", False)

    eliminated = None
    if not already_done and hints > 0 and not legendary:
        eliminated = _pick_eliminated(quest["options"], quest["correct"])
        await game_use_hint(callback.from_user.id)

    boost_line = "\n⚡ <b>Бонус x2 XP активен!</b>" if (not already_done and boosts > 0) else ""
    hint_line = "\n💡 <i>Подсказка применена — один неверный вариант исключён</i>" if eliminated is not None else ""
    done_line = "\n\n✅ <i>Квест пройден. Ответь ещё раз для повторения (XP не начисляется).</i>" if already_done else ""

    opts = _options_text(quest["options"], quest["correct"], None, eliminated)
    text = (
        f"{loc['emoji']} <b>{loc['name']}</b> › {html.escape(quest['title'])}\n\n"
        f"<i>{html.escape(quest['story'])}</i>\n\n"
        f"❓ <b>{html.escape(quest['question'])}</b>\n\n"
        f"{opts}"
        f"{boost_line}{hint_line}{done_line}"
    )

    kb = _quest_options_kb(loc_id, quest_id, quest["options"], quest["correct"], None, eliminated)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await state.set_state(GameState.in_quest)
    await state.update_data(
        loc_id=loc_id, quest_id=quest_id, eliminated=eliminated,
        shuffled_correct=quest["correct"], shuffled_options=quest["options"],
    )
    await callback.answer()


# ── Ответ на квест ─────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("game:answer:"))
async def game_answer(callback: CallbackQuery, state: FSMContext):

    parts = callback.data.split(":")
    loc_id, quest_id, answer_idx = parts[2], parts[3], int(parts[4])
    loc = LOCATIONS.get(loc_id) or WORLD_LOCATIONS.get(loc_id)
    quest = next((q for q in loc["quests"] if q["id"] == quest_id), None) if loc else None
    if not quest:
        await callback.answer("Квест не найден", show_alert=True)
        return

    state_data = await state.get_data()
    eliminated = state_data.get("eliminated")
    legendary = state_data.get("legendary", False)
    shuffled_correct = state_data.get("shuffled_correct", quest["correct"])
    shuffled_options = state_data.get("shuffled_options", quest["options"])

    is_correct = answer_idx == shuffled_correct
    completed = await game_get_completed_quests(callback.from_user.id)
    already_done = quest_id in completed

    player_before = await game_get_or_create_player(callback.from_user.id)
    level_before = parse_level(player_before["xp"])[0]
    streak = player_before.get("streak_days", 0) or 0
    mult = streak_multiplier(streak)

    xp_gained = 0
    coins_gained = 0
    rep_gained = 0
    penalty_text = ""

    today_str = date.today().isoformat()
    today_tasks = _get_today_tasks()

    if is_correct and not already_done:
        xp_raw = quest["xp"] * (2 if legendary else 1)
        boosts = player_before.get("xp_boost_charges", 0)
        if boosts > 0:
            xp_raw = int(xp_raw * 2)
            await game_use_xp_boost(callback.from_user.id)
        xp_gained = int(xp_raw * mult)
        coins_gained = quest["coins"] * (2 if legendary else 1)
        rep_gained = quest["rep"]
        await game_save_quest_result(callback.from_user.id, quest_id, loc_id, xp_gained, coins_gained, rep_gained)
        for tid in today_tasks:
            task = DAILY_TASKS[tid]
            if task["type"] == "complete_quests":
                await game_update_daily_task(callback.from_user.id, today_str, tid, 1, task["target"])
            elif task["type"] == "correct_answers":
                await game_update_daily_task(callback.from_user.id, today_str, tid, 1, task["target"])
    elif is_correct:
        rep_gained = quest["rep"] // 3
        await game_save_quest_result(callback.from_user.id, quest_id, loc_id, 0, 0, rep_gained)
        for tid in today_tasks:
            task = DAILY_TASKS[tid]
            if task["type"] == "correct_answers":
                await game_update_daily_task(callback.from_user.id, today_str, tid, 1, task["target"])
    else:
        if legendary and not already_done:
            xp_penalty = quest["xp"] // 2
            coins_penalty = quest["coins"] // 2
            await game_apply_legendary_penalty(callback.from_user.id, xp_penalty, coins_penalty)
            penalty_text = f"\n⚡ <b>Легендарный штраф:</b> -{xp_penalty} XP, -{coins_penalty} ИР"

    player_after = await game_get_or_create_player(callback.from_user.id)
    level_after = parse_level(player_after["xp"])[0]
    _, xp_in, xp_need = parse_level(player_after["xp"])

    level_up_text = ""
    if level_after > level_before:
        unlock = LEVEL_UNLOCKS.get(level_after, "")
        unlock_line = f"\n✨ {unlock}" if unlock else ""
        level_up_text = f"\n\n🎉 <b>УРОВЕНЬ {level_after}!{unlock_line}</b>"

    streak_bonus_text = ""
    if is_correct and not already_done and mult > 1.0:
        streak_bonus_text = f" (×{mult:.1f} серия)"

    opts = _options_text(shuffled_options, shuffled_correct, answer_idx, eliminated)

    if is_correct:
        result_header = "✅ <b>Верно!</b>"
        reward_line = (
            f"\n🎁 +{xp_gained} XP{streak_bonus_text}, +{coins_gained} ИР, +{rep_gained} реп."
            if not already_done else
            f"\n🔄 <i>Повтор: +{rep_gained} репутации</i>"
        )
    else:
        result_header = "❌ <b>Неверно.</b>"
        reward_line = penalty_text

    week_start = _current_week_start()
    if is_correct and not already_done and xp_gained > 0:
        await game_add_weekly_xp(callback.from_user.id, week_start, xp_gained)
        mentor_id = await game_get_mentor(callback.from_user.id)
        if mentor_id:
            await game_add_mentor_bonus(mentor_id, xp_gained)
            try:
                await callback.bot.send_message(
                    mentor_id,
                    f"👨‍🏫 Твой ученик ответил верно! Ты получил +{max(1, xp_gained//10)} XP бонуса наставника."
                )
            except Exception:
                pass

    new_achievements = []
    if is_correct:
        player_final = await game_get_or_create_player(callback.from_user.id)
        loc_prog = await game_get_location_progress(callback.from_user.id)
        completed_final = await game_get_completed_quests(callback.from_user.id)
        scenarios_done = await game_get_completed_scenarios(callback.from_user.id)
        today_daily = await game_get_daily_progress(callback.from_user.id, today_str)
        new_achievements = await _check_and_grant_achievements(
            callback.from_user.id, player_final, loc_prog, completed_final, scenarios_done, today_daily
        )

    ach_text = ""
    if new_achievements:
        ach_lines = "\n".join(f"  {a['emoji']} <b>{a['name']}</b> +{a['coins']} ИР" for a in new_achievements)
        ach_text = f"\n\n🏅 <b>Новые достижения!</b>\n{ach_lines}"

    text = (
        f"{loc['emoji']} <b>{loc['name']}</b> › {html.escape(quest['title'])}\n\n"
        f"{opts}\n\n"
        f"{result_header}{reward_line}\n\n"
        f"💡 <b>Объяснение:</b>\n{html.escape(quest['explanation'])}"
        f"{level_up_text}"
        f"{ach_text}\n\n"
        f"📊 Уровень {level_after} | XP {xp_in}/{xp_need}"
    )

    kb = _quest_options_kb(loc_id, quest_id, shuffled_options, shuffled_correct, answer_idx, eliminated, legendary=legendary)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await state.update_data(legendary=legendary)
    await callback.answer("✅ Верно!" if is_correct else "❌ Неверно")


@router.callback_query(F.data == "game:noop")
async def game_noop(callback: CallbackQuery):
    await callback.answer()


# ── Магазин ────────────────────────────────────────────────────────────────────

SHOP_ITEMS = {
    "hint": {
        "name": "💡 Подсказка",
        "desc": "Исключает один неверный вариант в следующем квесте",
        "price": 50,
    },
    "xp_boost": {
        "name": "⚡ Буст XP ×2",
        "desc": "Удваивает XP за следующий правильный ответ (первое прохождение)",
        "price": 150,
    },
}


@router.callback_query(F.data == "game:shop")
async def game_shop(callback: CallbackQuery):

    player = await game_get_or_create_player(callback.from_user.id)
    hints = player.get("hint_charges", 0)
    boosts = player.get("xp_boost_charges", 0)

    lines = [
        "🛒 <b>МАГАЗИН ИНВЕСТОРА</b>\n",
        f"💰 Ваш баланс: <b>{player['coins']:,} ИР</b>",
        f"💡 Подсказок в инвентаре: <b>{hints}</b>",
        f"⚡ Бустов XP в инвентаре: <b>{boosts}</b>\n",
        "<b>Товары:</b>",
    ]
    for key, item in SHOP_ITEMS.items():
        lines.append(f"{item['name']} — <b>{item['price']} ИР</b>\n   <i>{item['desc']}</i>")

    b = InlineKeyboardBuilder()
    for key, item in SHOP_ITEMS.items():
        b.button(text=f"Купить {item['name']} за {item['price']} ИР", callback_data=f"game:shop:buy:{key}")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("game:shop:buy:"))
async def game_shop_buy(callback: CallbackQuery):

    item_key = callback.data[len("game:shop:buy:"):]
    item = SHOP_ITEMS.get(item_key)
    if not item:
        await callback.answer("Товар не найден", show_alert=True)
        return

    ok = await game_add_shop_item(callback.from_user.id, item_key, item["price"])
    if not ok:
        await callback.answer("❌ Недостаточно ИнвестРублей!", show_alert=True)
        return

    await callback.answer(f"✅ Куплено: {item['name']}!", show_alert=True)
    callback.data = "game:shop"
    await game_shop(callback)


# ── Биржа ──────────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:exchange")
async def game_exchange(callback: CallbackQuery):

    player = await game_get_or_create_player(callback.from_user.id)
    loc_progress = await game_get_location_progress(callback.from_user.id)

    today_str = date.today().isoformat()
    for tid in _get_today_tasks():
        if DAILY_TASKS[tid]["type"] == "visit_exchange":
            await game_update_daily_task(callback.from_user.id, today_str, tid, 1, DAILY_TASKS[tid]["target"])

    lines = [
        f"📊 <b>БИРЖА МОСКВЫ-2030</b>",
        f"📅 {date.today().strftime('%d %b %Y')}\n",
        f"💰 Ваш баланс: <b>{player['coins']:,} ИР</b>\n",
    ]

    total_portfolio = 0
    b = InlineKeyboardBuilder()

    for loc_id, loc in LOCATIONS.items():
        cfg = STOCK_CONFIG.get(loc_id)
        if not cfg:
            continue
        price, change = _stock_info(loc_id)
        shares = loc_progress.get(loc_id, {}).get("shares", 0)
        value = shares * price
        total_portfolio += value
        arrow = "↑" if change >= 0 else "↓"
        sign = "+" if change >= 0 else ""
        lines.append(
            f"{loc['emoji']} <b>{loc['name']} · {cfg['ticker']}</b>\n"
            f"   Цена: <b>{price} ИР</b>  {arrow}{sign}{change:.1f}%\n"
            f"   У вас: {shares} акц. · Стоимость: {value} ИР\n"
        )
        b.button(
            text=f"{loc['emoji']} Торговать {cfg['ticker']} ({price} ИР)",
            callback_data=f"game:exchange:detail:{loc_id}",
        )

    lines.append(f"📈 Стоимость портфеля: <b>{total_portfolio} ИР</b>")
    lines.append(f"\n<i>Цены обновляются каждый день. Покупайте дёшево, продавайте дорого!</i>")

    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("game:exchange:detail:"))
async def game_exchange_detail(callback: CallbackQuery):

    loc_id = callback.data[len("game:exchange:detail:"):]
    loc = LOCATIONS.get(loc_id) or WORLD_LOCATIONS.get(loc_id)
    cfg = STOCK_CONFIG.get(loc_id)
    if not loc or not cfg:
        await callback.answer("Бумага не найдена", show_alert=True)
        return

    player = await game_get_or_create_player(callback.from_user.id)
    loc_progress = await game_get_location_progress(callback.from_user.id)
    shares = loc_progress.get(loc_id, {}).get("shares", 0)
    price, change = _stock_info(loc_id)
    arrow = "↑" if change >= 0 else "↓"
    sign = "+" if change >= 0 else ""

    text = (
        f"{loc['emoji']} <b>{loc['name']} · {cfg['ticker']}</b>\n\n"
        f"💹 Цена сегодня: <b>{price} ИР</b>  {arrow}{sign}{change:.1f}%\n"
        f"📦 У вас: <b>{shares} акций</b>\n"
        f"⚡ Пассивный доход: {shares} × {loc['income_per_hour']} = {shares * loc['income_per_hour']} ИР/час\n"
        f"💰 Баланс: <b>{player['coins']:,} ИР</b>\n\n"
        f"<b>Купить:</b>"
    )

    b = InlineKeyboardBuilder()
    for qty in [1, 3, 5]:
        cost = qty * price
        b.button(text=f"🟢 {qty} акц. за {cost} ИР", callback_data=f"game:exchange:buy:{loc_id}:{qty}")
    if shares > 0:
        text += "\n<b>Продать:</b>"
        for qty in [1, 3, 5]:
            if qty <= shares:
                gain = qty * price
                b.button(text=f"🔴 Продать {qty} за {gain} ИР", callback_data=f"game:exchange:sell:{loc_id}:{qty}")
    b.button(text="◀️ Назад к бирже", callback_data="game:exchange")
    b.adjust(3, 3, 1) if shares >= 5 else b.adjust(3, 1)

    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("game:exchange:buy:"))
async def game_exchange_buy(callback: CallbackQuery):

    parts = callback.data.split(":")
    loc_id, qty = parts[3], int(parts[4])
    cfg = STOCK_CONFIG.get(loc_id)
    if not cfg:
        await callback.answer("Бумага не найдена", show_alert=True)
        return

    price, _ = _stock_info(loc_id)
    cost = qty * price

    ok = await game_buy_shares(callback.from_user.id, loc_id, qty, cost)
    if not ok:
        await callback.answer(f"❌ Нужно {cost} ИР — недостаточно средств!", show_alert=True)
        return

    today_str = date.today().isoformat()
    for tid in _get_today_tasks():
        if DAILY_TASKS[tid]["type"] == "buy_stock":
            await game_update_daily_task(callback.from_user.id, today_str, tid, 1, DAILY_TASKS[tid]["target"])

    await callback.answer(f"✅ Куплено {qty} акций {cfg['ticker']} за {cost} ИР!", show_alert=True)
    callback.data = f"game:exchange:detail:{loc_id}"
    await game_exchange_detail(callback)


@router.callback_query(F.data.startswith("game:exchange:sell:"))
async def game_exchange_sell(callback: CallbackQuery):

    parts = callback.data.split(":")
    loc_id, qty = parts[3], int(parts[4])
    cfg = STOCK_CONFIG.get(loc_id)
    if not cfg:
        await callback.answer("Бумага не найдена", show_alert=True)
        return

    price, _ = _stock_info(loc_id)
    gain = qty * price

    ok = await game_sell_shares(callback.from_user.id, loc_id, qty, gain)
    if not ok:
        await callback.answer(f"❌ Недостаточно акций для продажи!", show_alert=True)
        return

    await callback.answer(f"✅ Продано {qty} акций {cfg['ticker']} за {gain} ИР!", show_alert=True)
    callback.data = f"game:exchange:detail:{loc_id}"
    await game_exchange_detail(callback)


# ── Портфель ───────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:portfolio")
async def game_portfolio(callback: CallbackQuery):

    loc_progress = await game_get_location_progress(callback.from_user.id)
    lines = ["💼 <b>МОЙ ПОРТФЕЛЬ</b>\n"]
    b = InlineKeyboardBuilder()
    total_income = 0

    for loc_id, loc in LOCATIONS.items():
        progress = loc_progress.get(loc_id, {})
        shares = progress.get("shares", 0)
        income = shares * loc["income_per_hour"]
        total_income += income
        last_collected = progress.get("last_collected")
        pending = _calc_pending(last_collected, income) if shares > 0 else 0

        lines.append(
            f"{loc['emoji']} <b>{loc['name']}</b>\n"
            f"   Акций: {shares} × {loc['income_per_hour']} ИР/ч = {income} ИР/ч\n"
            f"   Накоплено: <b>{pending} ИР</b>\n"
        )
        if shares > 0 and pending > 0:
            b.button(
                text=f"💰 Собрать {pending} ИР из {loc['name']}",
                callback_data=f"game:collect:{loc_id}",
            )

    lines.append(f"📈 Итого доходность: <b>{total_income} ИР/час</b>")
    lines.append("\n<i>Акции за квесты + покупка на Бирже. Заходи каждые 12 ч. — больше не копится.</i>")

    b.button(text="📊 Биржа", callback_data="game:exchange")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("game:collect:"))
async def game_collect(callback: CallbackQuery):

    loc_id = callback.data[len("game:collect:"):]
    loc = LOCATIONS.get(loc_id) or WORLD_LOCATIONS.get(loc_id)
    if not loc:
        await callback.answer("Локация не найдена", show_alert=True)
        return

    loc_progress = await game_get_location_progress(callback.from_user.id)
    progress = loc_progress.get(loc_id, {})
    shares = progress.get("shares", 0)
    income = shares * loc["income_per_hour"]
    pending = _calc_pending(progress.get("last_collected"), income)

    if pending <= 0:
        await callback.answer("Нечего собирать — приходи позже!", show_alert=True)
        return

    await game_collect_income(callback.from_user.id, loc_id, pending)

    today_str = date.today().isoformat()
    for tid in _get_today_tasks():
        if DAILY_TASKS[tid]["type"] == "collect_income":
            await game_update_daily_task(callback.from_user.id, today_str, tid, pending, DAILY_TASKS[tid]["target"])

    await callback.answer(f"💰 Собрано {pending} ИР из {loc['name']}!", show_alert=True)
    callback.data = "game:portfolio"
    await game_portfolio(callback)


# ── Профиль ────────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:profile")
async def game_profile(callback: CallbackQuery):

    player = await game_get_or_create_player(callback.from_user.id)
    completed = await game_get_completed_quests(callback.from_user.id)
    loc_progress = await game_get_location_progress(callback.from_user.id)

    level, xp_in, xp_need = parse_level(player["xp"])
    bar = xp_bar(xp_in, xp_need, 12)
    streak = player.get("streak_days", 0) or 0
    mult = streak_multiplier(streak)
    bonus_text = f" (+{int((mult-1)*100)}% XP)" if mult > 1.0 else ""

    total_quests = sum(len(loc["quests"]) for loc in LOCATIONS.values())
    done_quests = len(completed)
    total_rep = sum(p.get("reputation", 0) for p in loc_progress.values())

    hints = player.get("hint_charges", 0)
    boosts = player.get("xp_boost_charges", 0)

    next_unlock = next((f"Уровень {lvl}: {text}" for lvl, text in sorted(LEVEL_UNLOCKS.items()) if lvl > level), "")

    lines = [
        f"👤 <b>ПРОФИЛЬ ИГРОКА</b>\n",
        f"🎖️ Уровень: <b>{level}</b>",
        f"⭐ XP: {player['xp']:,} ({xp_in}/{xp_need} до ур. {level + 1})",
        f"[{bar}]",
        f"💰 ИнвестРубли: <b>{player['coins']:,}</b>",
        f"🔥 Серия дней: <b>{streak} дн.{bonus_text}</b>",
        f"\n📋 Квестов: {done_quests}/{total_quests}",
        f"🏅 Суммарная репутация: {total_rep}",
        f"💡 Подсказок: {hints} · ⚡ Бустов XP: {boosts}",
    ]

    if next_unlock:
        lines.append(f"\n🎯 Следующее: {next_unlock}")

    lines.append(f"\n<b>По локациям:</b>")
    for loc_id, loc in LOCATIONS.items():
        p = loc_progress.get(loc_id, {})
        rep = p.get("reputation", 0)
        shares = p.get("shares", 0)
        done = sum(1 for q in loc["quests"] if q["id"] in completed)
        rank = _get_rank(loc, rep)
        lines.append(
            f"{loc['emoji']} {loc['name']}: {done}/{len(loc['quests'])} квестов, "
            f"реп {rep} ({rank}), акций {shares}"
        )

    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="game:open")

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


# ── Ежедневные задания ────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:daily")
async def game_daily(callback: CallbackQuery):

    today_str = date.today().isoformat()
    today_tasks = _get_today_tasks()
    progress = await game_get_daily_progress(callback.from_user.id, today_str)

    lines = [
        "📅 <b>ЗАДАНИЯ ДНЯ</b>\n",
        f"<i>Сброс через {_time_until_reset()}</i>\n",
    ]

    b = InlineKeyboardBuilder()

    for tid in today_tasks:
        task = DAILY_TASKS[tid]
        p = progress.get(tid, {})
        cur = min(p.get("progress", 0), task["target"])
        completed = p.get("completed", 0)
        claimed = p.get("claimed", 0)
        filled = int(cur / task["target"] * 8) if task["target"] else 8
        bar = "█" * filled + "░" * (8 - filled)

        if claimed:
            status = "✅ Получено"
        elif completed:
            status = "🎁 Готово!"
        else:
            status = f"[{bar}] {cur}/{task['target']}"

        lines.append(
            f"<b>{task['desc']}</b>\n"
            f"   {status} · Награда: {task['coins']} ИР + {task['xp']} XP\n"
        )
        if completed and not claimed:
            b.button(text=f"🎁 Забрать: {task['desc']}", callback_data=f"game:daily:claim:{tid}")

    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("game:daily:claim:"))
async def game_daily_claim(callback: CallbackQuery):

    tid = callback.data[len("game:daily:claim:"):]
    task = DAILY_TASKS.get(tid)
    if not task:
        await callback.answer("Задание не найдено", show_alert=True)
        return

    today_str = date.today().isoformat()
    ok = await game_claim_daily_reward(callback.from_user.id, today_str, tid, task["xp"], task["coins"])
    if not ok:
        await callback.answer("Задание ещё не выполнено или уже получено!", show_alert=True)
        return

    await callback.answer(f"🎁 Получено: {task['coins']} ИР + {task['xp']} XP!", show_alert=True)
    callback.data = "game:daily"
    await game_daily(callback)


# ── Рейтинг ────────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:leaderboard")
async def game_leaderboard(callback: CallbackQuery):

    top = await game_get_leaderboard(15)
    my_rank = await game_get_player_rank(callback.from_user.id)

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = ["🏆 <b>РЕЙТИНГ ИНВЕСТОРОВ</b>\n"]

    for i, row in enumerate(top, 1):
        medal = medals.get(i, f"{i}.")
        name = html.escape(row.get("first_name") or row.get("username") or "Игрок")
        level = parse_level(row["xp"])[0]
        quests = row.get("quests_done", 0)
        lines.append(f"{medal} <b>{name}</b>  Ур.{level}  {row['xp']:,} XP  {quests} кв.")

    if my_rank and my_rank > 15:
        lines.append(f"\n📍 <b>Ваше место: #{my_rank}</b>")
    elif my_rank:
        lines.append(f"\n📍 Вы в топ-15 — место #{my_rank}")

    b = InlineKeyboardBuilder()
    b.button(text="⚡ Недельный турнир", callback_data="game:leaderboard:weekly")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data == "game:leaderboard:weekly")
async def game_leaderboard_weekly(callback: CallbackQuery):

    week_start = _current_week_start()
    top = await game_get_weekly_leaderboard(week_start, 15)
    my_xp = await game_get_my_weekly_xp(callback.from_user.id, week_start)
    my_rank = await game_get_weekly_rank(callback.from_user.id, week_start)

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [
        "⚡ <b>НЕДЕЛЬНЫЙ ТУРНИР</b>",
        f"<i>Сброс в понедельник · Топ-3 получают бонус!</i>\n",
    ]

    for i, row in enumerate(top, 1):
        medal = medals.get(i, f"{i}.")
        name = html.escape(row.get("first_name") or "Игрок")
        lines.append(f"{medal} <b>{name}</b>  {row['xp_gained']:,} XP за неделю")

    if not top:
        lines.append("<i>Пока никто не набрал XP на этой неделе. Будь первым!</i>")

    lines.append(f"\n📍 Ваш XP за неделю: <b>{my_xp:,}</b>  (место #{my_rank})")

    b = InlineKeyboardBuilder()
    b.button(text="🏆 Общий рейтинг", callback_data="game:leaderboard")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


# ── Достижения ────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:achievements")
async def game_achievements(callback: CallbackQuery):

    earned = await game_get_achievements(callback.from_user.id)
    total = len(ACHIEVEMENTS)
    done = len(earned)

    lines = [f"🏅 <b>ДОСТИЖЕНИЯ</b>  {done}/{total}\n"]

    for ach_id, ach in ACHIEVEMENTS.items():
        if ach_id in earned:
            lines.append(f"✅ {ach['emoji']} <b>{ach['name']}</b>\n   <i>{ach['desc']}</i>")
        else:
            lines.append(f"🔒 <b>{ach['name']}</b>\n   <i>{ach['desc']}</i>  (+{ach['coins']} ИР)")

    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="game:open")

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


# ── Сценарии продаж ───────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:scenarios")
async def game_scenarios(callback: CallbackQuery):

    completed = await game_get_completed_scenarios(callback.from_user.id)
    products: dict[str, list] = {}
    for sc in SALES_SCENARIOS:
        products.setdefault(sc["product"], []).append(sc)

    lines = [
        "🎭 <b>СЦЕНАРИИ ПРОДАЖ</b>\n",
        "<i>Отработай реальные возражения клиентов. Каждый правильный ответ — монеты и XP.</i>\n",
    ]

    b = InlineKeyboardBuilder()
    for product, scenarios in products.items():
        done = sum(1 for s in scenarios if s["id"] in completed)
        lines.append(f"<b>{product}</b>: {done}/{len(scenarios)}")
        for sc in scenarios:
            status = "✅" if sc["id"] in completed else "💬"
            b.button(
                text=f"{status} {sc['title']} [{sc['product']}]",
                callback_data=f"game:scenario:{sc['id']}",
            )

    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)

    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("game:scenario:") & ~F.data.startswith("game:scenario:answer:"))
async def game_scenario_show(callback: CallbackQuery, state: FSMContext):

    sc_id = callback.data[len("game:scenario:"):]
    sc = next((s for s in SALES_SCENARIOS if s["id"] == sc_id), None)
    if not sc:
        await callback.answer("Сценарий не найден", show_alert=True)
        return

    completed = await game_get_completed_scenarios(callback.from_user.id)
    already_done = sc_id in completed
    done_line = "\n\n✅ <i>Уже пройден. Можешь потренироваться снова (без награды).</i>" if already_done else ""

    options_text = "\n".join(f"{_NUM[i]} {html.escape(opt)}" for i, opt in enumerate(sc["options"]))

    text = (
        f"🎭 <b>{sc['title']}</b>  [{sc['product']}]\n\n"
        f"{sc['client']}\n"
        f"<i>«{html.escape(sc['objection'])}»</i>\n\n"
        f"<b>Как ответить?</b>\n{options_text}"
        f"{done_line}"
    )

    b = InlineKeyboardBuilder()
    for i in range(len(sc["options"])):
        b.button(text=_NUM[i], callback_data=f"game:scenario:answer:{sc_id}:{i}")
    b.button(text="◀️ К списку", callback_data="game:scenarios")
    b.adjust(len(sc["options"]), 1)

    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())
    await state.update_data(scenario_id=sc_id)
    await callback.answer()


@router.callback_query(F.data.startswith("game:scenario:answer:"))
async def game_scenario_answer(callback: CallbackQuery, state: FSMContext):

    parts = callback.data.split(":")
    sc_id, answer_idx = parts[3], int(parts[4])
    sc = next((s for s in SALES_SCENARIOS if s["id"] == sc_id), None)
    if not sc:
        await callback.answer("Сценарий не найден", show_alert=True)
        return

    is_correct = answer_idx == sc["correct"]
    completed = await game_get_completed_scenarios(callback.from_user.id)
    already_done = sc_id in completed

    xp_gained = sc["xp"] if (is_correct and not already_done) else 0
    coins_gained = sc["coins"] if (is_correct and not already_done) else 0

    if is_correct and not already_done:
        await game_save_scenario_result(callback.from_user.id, sc_id, coins_gained, xp_gained)
        await game_add_weekly_xp(callback.from_user.id, _current_week_start(), xp_gained)

    options_text = "\n".join(
        f"{'✅' if i == sc['correct'] else ('❌' if i == answer_idx else _NUM[i])} {html.escape(opt)}"
        for i, opt in enumerate(sc["options"])
    )

    if is_correct:
        result = "✅ <b>Верно!</b>"
        reward = f"\n🎁 +{xp_gained} XP, +{coins_gained} ИР" if not already_done else "\n🔄 <i>Повтор — без награды</i>"
    else:
        result = "❌ <b>Неверный ответ.</b>"
        reward = ""

    new_achievements = []
    if is_correct:
        player = await game_get_or_create_player(callback.from_user.id)
        loc_prog = await game_get_location_progress(callback.from_user.id)
        quests_done = await game_get_completed_quests(callback.from_user.id)
        scenarios_done = await game_get_completed_scenarios(callback.from_user.id)
        today_daily = await game_get_daily_progress(callback.from_user.id, date.today().isoformat())
        new_achievements = await _check_and_grant_achievements(
            callback.from_user.id, player, loc_prog, quests_done, scenarios_done, today_daily
        )

    ach_text = ""
    if new_achievements:
        ach_lines = "\n".join(f"  {a['emoji']} <b>{a['name']}</b> +{a['coins']} ИР" for a in new_achievements)
        ach_text = f"\n\n🏅 <b>Новые достижения!</b>\n{ach_lines}"

    text = (
        f"🎭 <b>{sc['title']}</b>  [{sc['product']}]\n\n"
        f"{sc['client']}\n"
        f"<i>«{html.escape(sc['objection'])}»</i>\n\n"
        f"{options_text}\n\n"
        f"{result}{reward}\n\n"
        f"💡 <b>Разбор:</b>\n{html.escape(sc['explanation'])}"
        f"{ach_text}"
    )

    b = InlineKeyboardBuilder()
    b.button(text="◀️ К списку сценариев", callback_data="game:scenarios")
    b.adjust(1)

    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())
    await state.clear()
    await callback.answer("✅ Верно!" if is_correct else "❌ Неверно")


# ── Фоновая задача: напоминание о серии ──────────────────────────────────────

# ── Гильдии ──────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:guild")
async def game_guild_menu(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    guild = await game_get_my_guild(user_id)

    if guild:
        members = await game_get_guild_members(guild["id"])
        lines = [f"{guild['emoji']} <b>{html.escape(guild['name'])}</b>",
                 f"👥 Участников: {guild['members']} | 🏆 Общий XP: {guild['total_xp']:,}",
                 "", "<b>Топ участников:</b>"]
        for i, m in enumerate(members[:10], 1):
            lvl = parse_level(m["xp"])[0]
            lines.append(f"{i}. {html.escape(m['first_name'])} · Ур.{lvl} · {m['xp']:,} XP")

        b = InlineKeyboardBuilder()
        b.button(text="📊 Рейтинг гильдий", callback_data="game:guild_leaderboard")
        b.button(text="🔑 Пригласить (код: #{code})".replace("{code}", str(guild["id"])), callback_data="game:guild_invite")
        b.button(text="ℹ️ Как работают гильдии?", callback_data="game:info:guild")
        b.button(text="🚪 Покинуть гильдию", callback_data="game:guild_leave")
        b.button(text="◀️ Назад", callback_data="game:open")
        b.adjust(1)
        await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    else:
        b = InlineKeyboardBuilder()
        b.button(text="⚔️ Создать гильдию", callback_data="game:guild_create")
        b.button(text="🔑 Вступить по коду", callback_data="game:guild_join")
        b.button(text="📊 Рейтинг гильдий", callback_data="game:guild_leaderboard")
        b.button(text="ℹ️ Как работают гильдии?", callback_data="game:info:guild")
        b.button(text="◀️ Назад", callback_data="game:open")
        b.adjust(1)
        await callback.message.edit_text(
            "🏰 <b>ГИЛЬДИИ</b>\n\nТы не состоишь ни в одной гильдии.\nСоздай свою или вступи по коду от товарища.",
            parse_mode="HTML", reply_markup=b.as_markup(),
        )
    await callback.answer()


@router.callback_query(F.data == "game:guild_invite")
async def game_guild_invite(callback: CallbackQuery):
    user_id = callback.from_user.id
    guild = await game_get_my_guild(user_id)

    if not guild:
        await callback.answer("Ты не в гильдии", show_alert=True)
        return

    await callback.answer()
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Моя гильдия", callback_data="game:guild")
    b.adjust(1)
    await callback.message.edit_text(
        f"🔑 <b>Код гильдии для приглашения:</b>\n\n"
        f"#{guild['id']}\n\n"
        f"Поделись этим кодом — коллеги вступят через меню Гильдии → Вступить по коду.",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )


@router.callback_query(F.data == "game:guild_create")
async def game_guild_create_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(GuildState.entering_name)
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Отмена", callback_data="game:guild")
    await callback.message.edit_text(
        "⚔️ <b>Создание гильдии</b>\n\nВведи название гильдии (до 30 символов):",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.message(GuildState.entering_name)
async def game_guild_name_input(message: Message, state: FSMContext):
    name = message.text.strip()[:30]
    if len(name) < 2:
        await message.answer("Слишком короткое название. Попробуй снова:")
        return
    await state.update_data(guild_name=name)
    await state.set_state(GuildState.entering_emoji)
    b = InlineKeyboardBuilder()
    for emoji in ["⚔️", "🛡️", "🦅", "🔥", "💎", "🏆", "🌟", "🐉"]:
        b.button(text=emoji, callback_data=f"game:guild_emoji:{emoji}")
    b.adjust(4)
    await message.answer(f"Название: <b>{name}</b>\n\nВыбери эмодзи для гильдии:", parse_mode="HTML", reply_markup=b.as_markup())


@router.callback_query(GuildState.entering_emoji, F.data.startswith("game:guild_emoji:"))
async def game_guild_emoji_input(callback: CallbackQuery, state: FSMContext):
    emoji = callback.data.split(":")[-1]
    data = await state.get_data()
    name = data.get("guild_name", "Гильдия")
    user_id = callback.from_user.id
    try:
        guild_id = await game_create_guild(user_id, name, emoji)
        await state.clear()
        b = InlineKeyboardBuilder()
        b.button(text="🏰 Моя гильдия", callback_data="game:guild")
        b.adjust(1)
        await callback.message.edit_text(
            f"✅ Гильдия <b>{emoji} {name}</b> создана!\n\n"
            f"🔑 <b>Код для вступления: #{guild_id}</b>\n"
            f"Поделись кодом с коллегами.",
            parse_mode="HTML", reply_markup=b.as_markup(),
        )
    except Exception:
        await callback.message.edit_text("❌ Название уже занято. Попробуй другое:", parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "game:guild_join")
async def game_guild_join_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(GuildState.entering_code)
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Отмена", callback_data="game:guild")
    await callback.message.edit_text(
        "🔑 <b>Вступить в гильдию</b>\n\nВведи код гильдии (число, например: 42):",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.message(GuildState.entering_code)
async def game_guild_code_input(message: Message, state: FSMContext):
    try:
        guild_id = int(message.text.strip().lstrip("#"))
    except ValueError:
        await message.answer("Неверный формат кода. Введи число:")
        return
    success = await game_join_guild(message.from_user.id, guild_id)
    await state.clear()
    if success:
        guild = await game_get_my_guild(message.from_user.id)
        b = InlineKeyboardBuilder()
        b.button(text="🏰 Моя гильдия", callback_data="game:guild")
        b.adjust(1)
        await message.answer(
            f"✅ Ты вступил в гильдию <b>{guild['emoji']} {guild['name']}</b>!",
            parse_mode="HTML", reply_markup=b.as_markup(),
        )
    else:
        b = InlineKeyboardBuilder()
        b.button(text="◀️ К гильдиям", callback_data="game:guild")
        b.adjust(1)
        await message.answer("❌ Гильдия с таким кодом не найдена.", reply_markup=b.as_markup())


@router.callback_query(F.data == "game:guild_leave")
async def game_guild_leave(callback: CallbackQuery, state: FSMContext):
    await game_leave_guild(callback.from_user.id)
    b = InlineKeyboardBuilder()
    b.button(text="🏰 Гильдии", callback_data="game:guild")
    b.adjust(1)
    await callback.message.edit_text("🚪 Ты покинул гильдию.", reply_markup=b.as_markup())
    await callback.answer()


@router.callback_query(F.data == "game:guild_leaderboard")
async def game_guild_leaderboard(callback: CallbackQuery):
    rows = await game_get_guild_leaderboard()
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>РЕЙТИНГ ГИЛЬДИЙ</b>\n"]
    for i, row in enumerate(rows):
        medal = medals[i] if i < 3 else f"{i+1}."
        lines.append(f"{medal} {row['emoji']} <b>{row['name']}</b> · {row['members']} чел. · {row['total_xp']:,} XP")
    if not rows:
        lines.append("Гильдий пока нет. Создай первую!")
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="game:guild")
    b.adjust(1)
    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


async def streak_reminder_task(bot) -> None:
    import asyncio
    from handlers.game_app import game_kb
    while True:
        await asyncio.sleep(3600)
        try:
            users = await game_get_streak_reminder_users()
            for u in users:
                hours_left = max(1, 24 - int(
                    (datetime.utcnow() - datetime.fromisoformat(u["last_active"])).total_seconds() / 3600
                ))
                try:
                    await bot.send_message(
                        u["user_id"],
                        f"🔥 <b>Твоя серия {u['streak_days']} дней сгорит примерно через {hours_left} ч!</b>\n\n"
                        f"Зайди в игру, чтобы сохранить серию.",
                        parse_mode="HTML",
                        reply_markup=game_kb(u["user_id"]),
                    )
                    await game_mark_streak_reminded(u["user_id"])
                except Exception:
                    pass
        except Exception:
            pass


# ── PvP Дуэль ────────────────────────────────────────────────────────────────

def _pick_duel_questions(n: int = 5) -> list[dict]:
    all_quests = []
    for loc in {**LOCATIONS, **WORLD_LOCATIONS}.values():
        for q in loc["quests"]:
            all_quests.append({
                "id": q["id"], "question": q["question"],
                "options": q["options"], "correct": q["correct"],
                "xp": q["xp"], "coins": q["coins"],
            })
    picked = random.sample(all_quests, min(n, len(all_quests)))
    return [_shuffle_quest_options(q) for q in picked]


@router.callback_query(F.data == "game:duel")
async def game_duel_menu(callback: CallbackQuery, state: FSMContext):
    b = InlineKeyboardBuilder()
    b.button(text="⚔️ Создать дуэль", callback_data="game:duel_create")
    b.button(text="ℹ️ Как работает дуэль?", callback_data="game:info:duel")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)
    await callback.message.edit_text(
        "⚔️ <b>PvP ДУЭЛЬ</b>\n\n"
        "Вызови коллегу на батл из 5 вопросов!\n\n"
        "• Ты отвечаешь на 5 вопросов прямо сейчас\n"
        "• Получаешь ссылку-вызов для соперника\n"
        "• Когда соперник ответит — узнаете результаты\n"
        "• Победитель получает <b>+500 XP, +300 ИР</b>",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:duel_create")
async def game_duel_create(callback: CallbackQuery, state: FSMContext):
    questions = _pick_duel_questions(5)
    duel_id = await game_create_duel(callback.from_user.id, json.dumps(questions, ensure_ascii=False))
    await state.update_data(duel_id=duel_id, duel_questions=questions, duel_idx=0, duel_score=0)
    await _send_duel_question(callback.message, state, questions, 0, edit=True)
    await callback.answer()


async def _send_duel_question(message, state: FSMContext, questions: list, idx: int, edit: bool = False):
    q = questions[idx]
    b = InlineKeyboardBuilder()
    for i in range(len(q["options"])):
        b.button(text=_NUM[i], callback_data=f"game:duel_ans:{idx}:{i}")
    b.adjust(len(q["options"]))
    opts = "\n".join(f"{_NUM[i]} {html.escape(opt)}" for i, opt in enumerate(q["options"]))
    text = (
        f"⚔️ <b>Дуэль — вопрос {idx+1}/{len(questions)}</b>\n\n"
        f"<b>{html.escape(q['question'])}</b>\n\n"
        f"{opts}"
    )
    if edit:
        await message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=b.as_markup())


@router.callback_query(F.data.startswith("game:duel_ans:"))
async def game_duel_answer(callback: CallbackQuery, state: FSMContext):
    _, _, idx_str, ans_str = callback.data.split(":")
    idx, ans = int(idx_str), int(ans_str)
    data = await state.get_data()
    questions = data.get("duel_questions", [])
    score = data.get("duel_score", 0)
    duel_id = data.get("duel_id")

    if idx >= len(questions):
        await callback.answer()
        return

    q = questions[idx]
    is_correct = (ans == q["correct"])
    if is_correct:
        score += 1

    result_icon = "✅" if is_correct else "❌"
    next_idx = idx + 1

    if next_idx < len(questions):
        await state.update_data(duel_score=score)
        await callback.answer(f"{result_icon} {'Верно!' if is_correct else 'Неверно!'}")
        await _send_duel_question(callback.message, state, questions, next_idx, edit=True)
    else:
        # Дуэль завершена для этого игрока
        res = await game_save_duel_result(duel_id, callback.from_user.id, score)
        user_id = callback.from_user.id
        bot = callback.bot

        if res["challenger_done"] and res["opponent_done"]:
            duel = res["duel"]
            c_score = duel["challenger_score"]
            o_score = duel["opponent_score"]
            if c_score > o_score:
                winner_id = duel["challenger_id"]
            elif o_score > c_score:
                winner_id = duel["opponent_id"]
            else:
                winner_id = None

            result_text = (
                f"⚔️ <b>Дуэль завершена!</b>\n\n"
                f"Счёт: {c_score}/5 vs {o_score}/5\n"
            )
            if winner_id:
                result_text += "🏆 <b>Победитель получает +500 XP, +300 ИР!</b>"
                await game_update_player(winner_id, xp=500, coins=300)
            else:
                result_text += "🤝 <b>Ничья! Оба получают +150 XP.</b>"
                await game_update_player(duel["challenger_id"], xp=150)
                await game_update_player(duel["opponent_id"], xp=150)

            b = InlineKeyboardBuilder()
            b.button(text="🎮 В игру", callback_data="game:open")
            b.adjust(1)
            await callback.message.edit_text(result_text, parse_mode="HTML", reply_markup=b.as_markup())
            # Уведомить второго игрока
            other_id = duel["opponent_id"] if user_id == duel["challenger_id"] else duel["challenger_id"]
            try:
                b_notify = InlineKeyboardBuilder()
                b_notify.button(text="🎮 В игру", callback_data="game:open")
                b_notify.adjust(1)
                await bot.send_message(
                    other_id, result_text, parse_mode="HTML", reply_markup=b_notify.as_markup()
                )
            except Exception:
                pass
        else:
            bot_info = await bot.get_me()
            invite_link = f"https://t.me/{bot_info.username}?start=duel_{duel_id}"
            b = InlineKeyboardBuilder()
            b.button(text="🎮 В игру", callback_data="game:open")
            b.adjust(1)
            await callback.message.edit_text(
                f"⚔️ Твой счёт: <b>{score}/5</b>\n\n"
                f"Отправь ссылку сопернику:\n<code>{invite_link}</code>\n\n"
                "Когда он ответит — ты получишь уведомление!",
                parse_mode="HTML", reply_markup=b.as_markup(),
            )
        await state.clear()
        await callback.answer()


# ── Наставничество ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "game:mentor")
async def game_mentor_menu(callback: CallbackQuery):

    user_id = callback.from_user.id
    mentor_id = await game_get_mentor(user_id)
    mentees = await game_get_mentees(user_id)
    bot_info = await callback.bot.get_me()

    lines = ["👨‍🏫 <b>НАСТАВНИЧЕСТВО</b>\n"]

    if mentor_id:
        lines.append(f"📌 У тебя есть наставник (ID:{mentor_id})")
    else:
        lines.append("📌 У тебя нет наставника.")

    if mentees:
        lines.append(f"\n👥 <b>Твои ученики ({len(mentees)}):</b>")
        for m in mentees:
            lvl = parse_level(m["xp"])[0]
            lines.append(f"• {html.escape(m['first_name'])} · Ур.{lvl} · {m['xp']:,} XP")
        lines.append("\n✨ Ты получаешь <b>+10% XP</b> каждый раз, когда ученик отвечает верно.")
    else:
        lines.append("\n👥 Учеников пока нет.")

    invite_link = f"https://t.me/{bot_info.username}?start=mentor_{user_id}"
    lines.append(f"\n🔗 <b>Ссылка для учеников:</b>\n<code>{invite_link}</code>")

    b = InlineKeyboardBuilder()
    b.button(text="ℹ️ Как работает наставничество?", callback_data="game:info:mentor")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)
    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()


# ── Совместные квесты ─────────────────────────────────────────────────────────

def _pick_random_quest() -> tuple[str, str, dict]:
    """Returns (loc_id, quest_id, quest_dict)."""
    all_quests = []
    for loc_id, loc in {**LOCATIONS, **WORLD_LOCATIONS}.items():
        for q in loc["quests"]:
            all_quests.append((loc_id, q["id"], q))
    return random.choice(all_quests)


@router.callback_query(F.data == "game:coop")
async def game_coop_intro(callback: CallbackQuery):
    b = InlineKeyboardBuilder()
    b.button(text="🤝 Создать совместный квест", callback_data="game:coop_create")
    b.button(text="ℹ️ Как это работает?", callback_data="game:info:coop")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)
    await callback.message.edit_text(
        "🤝 <b>СОВМЕСТНЫЙ КВЕСТ</b>\n\n"
        "Реши инвестиционную задачу вместе с коллегой!\n\n"
        "• Ты и партнёр отвечаете на один вопрос независимо\n"
        "• Если оба ответили верно — каждый получает <b>1.5× награду</b>\n"
        "• Нажми «Создать» — ответь на вопрос и отправь ссылку партнёру",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data == "game:coop_create")
async def game_coop_menu(callback: CallbackQuery, state: FSMContext):
    loc_id, quest_id, quest = _pick_random_quest()
    quest = _shuffle_quest_options(quest)
    session_id = await game_create_coop(
        callback.from_user.id, quest_id, loc_id,
        json.dumps(quest, ensure_ascii=False),
    )
    await state.update_data(coop_session_id=session_id, coop_quest=quest, coop_loc_id=loc_id)
    bot_info = await callback.bot.get_me()
    invite_link = f"https://t.me/{bot_info.username}?start=coop_{session_id}"

    b = InlineKeyboardBuilder()
    b.button(text="▶️ Ответить прямо сейчас", callback_data=f"game:coop_answer:{session_id}")
    b.button(text="◀️ Назад", callback_data="game:open")
    b.adjust(1)
    await callback.message.edit_text(
        f"🤝 <b>СОВМЕСТНЫЙ КВЕСТ</b>\n\n"
        f"Вопрос: <b>{html.escape(quest['question'])}</b>\n\n"
        f"Пригласи партнёра:\n<code>{invite_link}</code>\n\n"
        "Если оба ответите правильно — получите <b>×1.5 награду!</b>",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:coop_answer:"))
async def game_coop_show_question(callback: CallbackQuery, state: FSMContext):
    session_id = int(callback.data.split(":")[-1])
    sess = await game_get_coop(session_id)
    if not sess:
        await callback.answer("Сессия не найдена", show_alert=True)
        return
    quest = json.loads(sess["quest_json"])
    b = InlineKeyboardBuilder()
    for i in range(len(quest["options"])):
        b.button(text=_NUM[i], callback_data=f"game:coop_opt:{session_id}:{i}")
    b.adjust(len(quest["options"]))
    opts = "\n".join(f"{_NUM[i]} {html.escape(opt)}" for i, opt in enumerate(quest["options"]))
    await callback.message.edit_text(
        f"🤝 <b>Совместный квест</b>\n\n<b>{html.escape(quest['question'])}</b>\n\n{opts}",
        parse_mode="HTML", reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:coop_opt:"))
async def game_coop_option(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    session_id, ans = int(parts[2]), int(parts[3])
    sess = await game_get_coop(session_id)
    if not sess:
        await callback.answer()
        return
    if sess.get("status") == "completed":
        await callback.answer("Квест уже завершён!", show_alert=True)
        return
    quest = json.loads(sess["quest_json"])
    is_correct = (ans == quest["correct"])
    user_id = callback.from_user.id

    result = await game_save_coop_answer(session_id, user_id, is_correct)
    sess_updated = result["session"]

    if result["both_done"]:
        both_correct = sess_updated["initiator_correct"] == 1 and sess_updated["partner_correct"] == 1
        mult = 1.5 if both_correct else 1.0
        xp_gain = int(quest["xp"] * mult) if is_correct else 0
        coins_gain = int(quest["coins"] * mult) if is_correct else 0

        if xp_gain:
            await game_update_player(user_id, xp=xp_gain, coins=coins_gain)

        if both_correct:
            result_text = (
                f"🤝 <b>Совместный квест завершён!</b>\n\n"
                f"✅ Оба ответили верно! ×1.5 награда!\n\n"
                f"Ты получил: +{xp_gain} XP, +{coins_gain} ИР"
            )
        elif is_correct:
            result_text = (
                f"🤝 <b>Совместный квест завершён!</b>\n\n"
                f"⚠️ Партнёр ошибся — стандартная награда.\n\n"
                f"Ты получил: +{xp_gain} XP, +{coins_gain} ИР"
            )
        else:
            result_text = (
                f"🤝 <b>Совместный квест завершён!</b>\n\n"
                f"❌ Ты ошибся — наград нет.\n\n"
                f"Ты получил: +0 XP, +0 ИР"
            )
        b = InlineKeyboardBuilder()
        b.button(text="🎮 В игру", callback_data="game:open")
        b.adjust(1)
        await callback.message.edit_text(result_text, parse_mode="HTML", reply_markup=b.as_markup())

        # Notify partner
        other_id = sess_updated["partner_id"] if user_id == sess_updated["initiator_id"] else sess_updated["initiator_id"]
        partner_correct = sess_updated["partner_correct"] if user_id == sess_updated["initiator_id"] else sess_updated["initiator_correct"]
        partner_xp = int(quest["xp"] * mult) if partner_correct else 0
        partner_coins = int(quest["coins"] * mult) if partner_correct else 0
        if partner_xp:
            await game_update_player(other_id, xp=partner_xp, coins=partner_coins)
        if other_id:
            try:
                await callback.bot.send_message(
                    other_id,
                    f"🤝 <b>Совместный квест завершён!</b>\n\n"
                    f"{'✅ Оба ответили верно!' if both_correct else '⚠️ Кто-то ошибся.'}\n"
                    f"Ты получил: +{partner_xp} XP, +{partner_coins} ИР",
                    parse_mode="HTML",
                )
            except Exception:
                pass
    else:
        icon = "✅" if is_correct else "❌"
        b = InlineKeyboardBuilder()
        b.button(text="🎮 В игру", callback_data="game:open")
        b.adjust(1)
        await callback.message.edit_text(
            f"{icon} Ответ принят! Ждём партнёра...",
            reply_markup=b.as_markup(),
        )
    await callback.answer()
