import logging
import re
import base64

from anthropic import AsyncAnthropic
from config import ANTHROPIC_API_KEY
from prompts.templates import (
    build_client_prompt,
    build_feedback_prompt,
    build_hint_prompt,
    build_mid_feedback_prompt,
    build_summary_prompt,
    STAGE_OPENING_TRIGGERS,
)

_client: AsyncAnthropic | None = None

log = logging.getLogger(__name__)


def _strip_markdown(text: str) -> str:
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text, flags=re.DOTALL)
    text = re.sub(r'\*([^\s*][^*\n]*?)\*', r'\1', text)
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    return text


def _get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    return _client

_OPENING_TRIGGER = "Начни диалог — поздоровайся и кратко озвучь свою задачу (1–2 предложения)."


def _to_claude_messages(messages: list) -> list:
    """
    Convert session messages to Claude API format.
    Client messages → assistant role, employee messages → user role.
    Always prepends a synthetic user trigger so the first turn is 'user'.
    """
    result = [{"role": "user", "content": _OPENING_TRIGGER}]
    for msg in messages:
        role = "assistant" if msg["role"] == "client" else "user"
        result.append({"role": role, "content": msg["content"]})
    return result


async def get_opening_message(
    profile: dict,
    stage: str,
    product: str | None,
    difficulty: str = "medium",
    mode: str = "full",
    hidden_product: str | None = None,
    objection_text: str | None = None,
) -> str:
    system = build_client_prompt(profile, stage, product, difficulty, mode, hidden_product, objection_text)
    if mode == "objection" and objection_text:
        trigger = f"Открой диалог — произнеси своё возражение: «{objection_text}»"
    else:
        trigger = STAGE_OPENING_TRIGGERS.get(stage, _OPENING_TRIGGER)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=200,
        system=system,
        messages=[{"role": "user", "content": trigger}],
    )
    return response.content[0].text.strip()


async def continue_dialog(
    profile: dict,
    stage: str,
    messages: list,
    product: str | None,
    difficulty: str = "medium",
    mode: str = "full",
    hidden_product: str | None = None,
    objection_text: str | None = None,
) -> str:
    system = build_client_prompt(profile, stage, product, difficulty, mode, hidden_product, objection_text)
    claude_msgs = _to_claude_messages(messages)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=350,
        system=system,
        messages=claude_msgs[-22:],
    )
    return response.content[0].text.strip()


async def get_feedback(
    messages: list,
    last_employee: str,
    stage: str,
    product: str | None,
    mode: str = "full",
    hidden_product: str | None = None,
) -> str:
    prompt = build_feedback_prompt(messages, last_employee, stage, product, mode, hidden_product)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )
    return _strip_markdown(response.content[0].text.strip())


async def get_hint(
    messages: list,
    stage: str,
    product: str | None,
    mode: str = "full",
    hidden_product: str | None = None,
) -> str:
    prompt = build_hint_prompt(messages, stage, product, mode, hidden_product)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )
    return _strip_markdown(response.content[0].text.strip())


async def get_mid_feedback(
    messages: list,
    stage: str,
    product: str | None,
    profile: dict,
    mode: str = "full",
    hidden_product: str | None = None,
) -> str:
    prompt = build_mid_feedback_prompt(messages, stage, product, profile, mode, hidden_product)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )
    return _strip_markdown(response.content[0].text.strip())


async def get_session_summary(
    messages: list,
    stage: str,
    product: str | None,
    profile: dict,
    mode: str = "full",
    hidden_product: str | None = None,
) -> str:
    prompt = build_summary_prompt(messages, stage, product, profile, mode, hidden_product)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )
    return _strip_markdown(response.content[0].text.strip())


async def analyze_news_impact(news_text: str, product_id: str) -> str:
    from prompts.news_prompts import build_news_analysis_prompt
    prompt = build_news_analysis_prompt(news_text, product_id)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=900,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


async def analyze_stock(ticker: str, company_name: str, data: dict) -> str:
    """AI investment analysis based on collected market data."""
    sections = []

    price_info = data.get("price") or {}
    if price_info:
        price = price_info.get("price")
        change = price_info.get("change_pct")
        mcap = price_info.get("market_cap")
        line = f"Текущая цена: {price} ₽"
        if change is not None:
            line += f" ({'+' if float(change) >= 0 else ''}{change}%)"
        if mcap:
            line += f", капитализация: {mcap:,.0f} ₽"
        sections.append(line)

    mult = data.get("multipliers") or {}
    if mult:
        m_lines = []
        labels = {"p_e": "P/E", "p_s": "P/S", "ev_ebitda": "EV/EBITDA",
                  "p_bv": "P/BV", "roe": "ROE", "debt_ebitda": "Долг/EBITDA"}
        for k, label in labels.items():
            if mult.get(k):
                m_lines.append(f"{label}={mult[k]}")
        if m_lines:
            sections.append("Мультипликаторы: " + ", ".join(m_lines))

    fin = data.get("financials") or {}
    if fin and fin.get("years") and fin.get("metrics"):
        years = fin["years"]
        metrics = fin["metrics"]
        fin_lines = [f"Годы: {', '.join(years)}"]
        metric_labels = {"revenue": "Выручка", "ebitda": "EBITDA",
                         "net_profit": "Чист.прибыль", "net_debt": "Чист.долг"}
        for key, label in metric_labels.items():
            vals = metrics.get(key, [])
            if vals:
                fin_lines.append(f"{label}: {', '.join(str(v or '—') for v in vals)} млрд ₽")
        sections.append("\n".join(fin_lines))

    divs_moex = data.get("dividends_moex") or []
    if divs_moex:
        recent = divs_moex[:5]
        div_lines = ["История дивидендов (MOEX):"]
        for d in recent:
            div_lines.append(
                f"  {d.get('registryclosedate', '?')}: {d.get('value', '?')} {d.get('currencyid', 'RUB')}"
            )
        sections.append("\n".join(div_lines))

    dohod = data.get("dohod") or {}
    if dohod:
        d_lines = []
        if dohod.get("dsi"):
            d_lines.append(f"DSI (стабильность дивидендов): {dohod['dsi']}")
        if dohod.get("next_amount"):
            d_lines.append(
                f"Прогноз дивиденда: {dohod['next_amount']} ₽"
                + (f" | доходность {dohod['next_yield']}" if dohod.get("next_yield") else "")
            )
            if dohod.get("next_date"):
                d_lines.append(f"Дата отсечки: {dohod['next_date']}")
        if dohod.get("history"):
            hist = dohod["history"][:3]
            d_lines.append("История (Dohod.ru): " + "; ".join(
                f"{h.get('period', '?')} — {h.get('amount', '?')} ({h.get('yield', '?')})"
                for h in hist
            ))
        if d_lines:
            sections.append("\n".join(d_lines))

    data_block = "\n\n".join(sections) if sections else "Подробные данные временно недоступны."

    prompt = (
        f"Ты — опытный российский инвестиционный аналитик. Проведи краткий анализ акции "
        f"{company_name} (тикер: {ticker}) на основе следующих данных:\n\n"
        f"{data_block}\n\n"
        f"Ответь строго в таком формате. Разрешены ТОЛЬКО теги <b> и <i> — никаких других HTML-тегов.\n\n"
        f"<b>📊 Оценка по мультипликаторам</b>\n"
        f"[2-3 предложения: дорого/дёшево относительно сектора, ключевые числа]\n\n"
        f"<b>💸 Дивидендный профиль</b>\n"
        f"[2-3 предложения: стабильность, доходность, прогноз]\n\n"
        f"<b>📈 Динамика бизнеса</b>\n"
        f"[2-3 предложения: рост выручки/прибыли, тренд]\n\n"
        f"<b>⚠️ Ключевые риски</b>\n"
        f"[2-3 конкретных риска для этой компании]\n\n"
        f"<b>✅ Инвестиционный тезис</b>\n"
        f"[1-2 предложения: покупать/держать/продавать и почему]\n\n"
        f"Используй только предоставленные данные. Не придумывай числа. "
        f"Если данных не хватает по какому-то разделу — честно скажи об этом. "
        f"НЕ используй теги ul, li, br, p, h1-h6, a или любые другие HTML-теги кроме b и i."
    )
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


async def analyze_financial_report_pdf(pdf_bytes: bytes, company_name: str, report_title: str) -> str:
    """Analyze a financial report PDF using Claude's document API."""
    import base64
    pdf_b64 = base64.standard_b64encode(pdf_bytes).decode()
    prompt = (
        f"Ты — опытный финансовый аналитик. Проанализируй финансовую отчётность компании "
        f"{company_name} ({report_title}).\n\n"
        f"Ответь структурированно:\n\n"
        f"<b>📊 Ключевые финансовые показатели</b>\n"
        f"[Выручка, EBITDA, чистая прибыль, долг — с динамикой год к году]\n\n"
        f"<b>💰 Рентабельность и эффективность</b>\n"
        f"[Маржинальность, ROE, ROA, оборачиваемость]\n\n"
        f"<b>🏦 Долговая нагрузка</b>\n"
        f"[Долг/EBITDA, покрытие процентов, структура обязательств]\n\n"
        f"<b>📈 Тренды и динамика</b>\n"
        f"[Рост/падение ключевых метрик, на что обратить внимание]\n\n"
        f"<b>⚠️ Риски из отчётности</b>\n"
        f"[Конкретные риски, упомянутые в документе]\n\n"
        f"<b>✅ Вывод</b>\n"
        f"[1-2 предложения: общая оценка финансового состояния компании]\n\n"
        f"Используй только данные из документа. Цифры приводи в рублях или валюте отчётности."
    )
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "document",
                    "source": {
                        "type": "base64",
                        "media_type": "application/pdf",
                        "data": pdf_b64,
                    },
                },
                {"type": "text", "text": prompt},
            ],
        }],
    )
    return response.content[0].text.strip()


async def explain_news_simple(analysis_text: str, product_id: str) -> str:
    from prompts.news_prompts import build_simple_explanation_prompt
    prompt = build_simple_explanation_prompt(analysis_text, product_id)
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=400,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def _build_teacher_system() -> str:
    return (
        "Ты — опытный преподаватель финансовых рынков, инвестиций и макроэкономики. "
        "Твоя аудитория — сотрудники банков, которые хотят углубить знания.\n\n"
        "Правила работы:\n"
        "• Давай максимально подробные, структурированные ответы с объяснениями и примерами\n"
        "• Всегда объясняй термины простым языком, приводи реальные примеры из российского и мирового рынка\n"
        "• Если пользователь допустил концептуальную ошибку или заблуждение — "
        "мягко исправь его, объясни правильную концепцию и почему возникло заблуждение\n"
        "• Запоминай контекст диалога: ссылайся на предыдущие вопросы и исправленные ошибки\n"
        "• Структурируй ответы: используй заголовки, списки, выделяй ключевые мысли\n"
        "• При анализе документов, таблиц или статей — давай конкретный детальный анализ "
        "с выводами и практическим применением\n"
        "• Всегда указывай практическую ценность знания для работы банковского сотрудника\n"
        "• Отвечай только на русском языке\n\n"
        "Форматирование: используй HTML-теги <b> для заголовков и важных терминов, "
        "<i> для примеров и цитат. Никакого Markdown."
    )


async def teacher_chat(messages: list) -> str:
    """Multi-turn educational conversation on markets/investments/macroeconomics."""
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=_build_teacher_system(),
        messages=messages[-30:],
    )
    return response.content[0].text.strip()


async def analyze_news_screenshot(image_bytes: bytes, product_id: str) -> str:
    """Analyze a news screenshot image using Claude vision."""
    from prompts.news_prompts import PRODUCT_NAMES, _PRODUCT_CONTEXTS
    product_name = PRODUCT_NAMES.get(product_id, product_id)
    context = _PRODUCT_CONTEXTS.get(product_id, "")

    if product_id == "general":
        client_advice = (
            "💼 <b>Новому клиенту:</b> [1–2 предложения: какой инструмент из линейки Альфа-Банка "
            "наиболее актуален в текущей ситуации и почему]\n\n"
            "📋 <b>Действующему клиенту:</b> [1–2 предложения: держать, докупать или фиксировать прибыль]"
        )
    else:
        client_advice = (
            f"💼 <b>Новому клиенту:</b> [1–2 предложения: стоит ли входить в «{product_name}» "
            f"с учётом этой новости]\n\n"
            f"📋 <b>Действующему клиенту</b> (уже оформившему «{product_name}»): "
            f"[1–2 предложения: ждать / докупать / выходить]"
        )

    prompt = (
        f"Ты — инвестиционный аналитик Альфа-Банка. Перед тобой скриншот новости. "
        f"Прочитай текст на изображении и проанализируй влияние этой новости на продукт.\n\n"
        f"ПРОДУКТ: {product_name}\n"
        f"ХАРАКТЕРИСТИКИ: {context}\n\n"
        f"Ответь строго в следующем формате (HTML-теги <b> и <i>):\n\n"
        f"📰 <b>Анализ влияния новости</b>\n\n"
        f"📌 <b>Продукт:</b> {product_name}\n"
        f"[📈 Влияние: Позитивное / 📉 Влияние: Негативное / ➡️ Влияние: Нейтральное]\n\n"
        f"[3–5 предложений: о чём новость и механизм влияния на данный продукт]\n\n"
        f"{client_advice}\n\n"
        f"⚠️ <i>Не является инвестиционной рекомендацией.</i>"
    )

    img_b64 = base64.standard_b64encode(image_bytes).decode()
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=900,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": img_b64,
                    },
                },
                {"type": "text", "text": prompt},
            ],
        }],
    )
    return response.content[0].text.strip()


async def analyze_book_content(text: str, filename: str) -> str:
    """Analyze a book's text content and return structured summary with key insights."""
    prompt = (
        f"Ты — опытный аналитик инвестиционной литературы. "
        f"Проанализируй книгу «{filename}».\n\n"
        f"СОДЕРЖИМОЕ:\n{text[:18000]}\n\n"
        f"Дай развёрнутый анализ (HTML-теги <b> и <i>, без markdown-форматирования):\n\n"
        f"<b>📖 Краткое содержание</b>\n"
        f"[3-4 абзаца: о чём книга, главные темы и идеи]\n\n"
        f"<b>💡 Ключевые концепции</b>\n"
        f"[5-7 главных идей с кратким объяснением каждой]\n\n"
        f"<b>🎯 Основные выводы</b>\n"
        f"[5-7 практических выводов для инвестора]\n\n"
        f"<b>💰 Применение на практике</b>\n"
        f"[2-3 предложения: как использовать знания в работе банковского сотрудника]\n\n"
        f"<b>⭐ Кому рекомендована</b>\n"
        f"[1-2 предложения: целевая аудитория книги]"
    )
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=3000,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


async def generate_book_quiz(book_title: str, book_author: str, summary_text: str) -> list[dict]:
    """Generate 20 multiple-choice quiz questions about a book."""
    import json as _json
    prompt = (
        f"Создай тест по инвестиционной книге «{book_title}» автора {book_author}.\n\n"
        f"Материал для тестирования:\n{summary_text}\n\n"
        f"Сгенерируй ровно 20 вопросов на русском языке с 4 вариантами ответа (A, B, C, D).\n"
        f"Вопросы должны проверять понимание ключевых идей и концепций книги. Уровень — средний.\n\n"
        f"Верни ТОЛЬКО валидный JSON-массив без пояснений, точно в этом формате:\n"
        f'[{{"question":"...","A":"...","B":"...","C":"...","D":"...","correct":"A","explanation":"краткое объяснение 1-2 предложения"}}]'
    )
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=6000,
        messages=[{"role": "user", "content": prompt}],
    )
    text = response.content[0].text.strip()
    if "```" in text:
        parts = text.split("```")
        text = parts[1] if len(parts) > 1 else parts[0]
        if text.startswith("json"):
            text = text[4:].strip()
    questions = _json.loads(text)
    return questions[:20] if isinstance(questions, list) else []


async def teacher_chat_with_pdf(history: list, pdf_bytes: bytes, filename: str, question: str) -> str:
    """Teacher response when user sends a PDF. Uses Claude document API for the current turn."""
    pdf_b64 = base64.standard_b64encode(pdf_bytes).decode()
    messages = list(history) + [{
        "role": "user",
        "content": [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": pdf_b64,
                },
                "title": filename,
            },
            {"type": "text", "text": question},
        ],
    }]
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=_build_teacher_system(),
        messages=messages[-30:],
    )
    return response.content[0].text.strip()


# ── «Я — клиент» и «Продукты» ────────────────────────────────────────────────

async def employee_reply(messages: list, product: str) -> str:
    """Реплика эталонного сотрудника. Клиента играет пользователь."""
    from prompts.reverse_prompts import EMPLOYEE_TURN_REMINDER, build_employee_prompt
    turns = [
        {"role": "user" if m["role"] == "client" else "assistant", "content": m["content"]}
        for m in messages[-21:]
    ]
    while turns[0]["role"] != "user":
        turns.pop(0)
    turns[-1]["content"] += f"\n\n{EMPLOYEE_TURN_REMINDER}"
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=3500,
        # Короткое обдумывание: без него модель ошибается в расчётах и сбивается на канцелярит
        thinking={"type": "enabled", "budget_tokens": 2048},
        # Инструкция одинакова для всех реплик по продукту: из кэша (5 минут) она примерно в 10 раз дешевле
        system=[{
            "type": "text",
            "text": build_employee_prompt(product),
            "cache_control": {"type": "ephemeral"},
        }],
        messages=turns,
    )
    usage = response.usage
    log.info("employee_reply tokens: in=%s cache_write=%s cache_read=%s out=%s", usage.input_tokens,
             usage.cache_creation_input_tokens, usage.cache_read_input_tokens, usage.output_tokens)
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise RuntimeError(f"empty employee reply, stop_reason={response.stop_reason}")
    return _strip_markdown(text).strip("«»\"")


async def explain_employee_reply(messages: list, product: str) -> str:
    from prompts.reverse_prompts import build_why_prompt
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{"role": "user", "content": build_why_prompt(messages, product)}],
    )
    return _strip_markdown(response.content[0].text.strip())


async def reverse_summary(messages: list, product: str) -> str:
    from prompts.reverse_prompts import build_reverse_summary_prompt
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{"role": "user", "content": build_reverse_summary_prompt(messages, product)}],
    )
    return _strip_markdown(response.content[0].text.strip())


async def product_answer(history: list, product: str) -> str:
    """Ответ наставника на вопрос по продукту."""
    from prompts.reverse_prompts import build_product_qa_prompt
    turns = history[-9:]
    while turns[0]["role"] != "user":
        turns = turns[1:]
    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1200,
        system=build_product_qa_prompt(product),
        messages=turns,
    )
    return _strip_markdown(response.content[0].text.strip())
