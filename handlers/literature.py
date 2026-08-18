import io
import re

from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import ADMIN_IDS
from states.literature import Literature
from services.claude import analyze_book_content, generate_book_quiz, teacher_chat_with_pdf

router = Router()

# ── Popular books data ────────────────────────────────────────────────────────

POPULAR_BOOKS = [
    {
        "id": "intelligent_investor",
        "title": "Разумный инвестор",
        "author": "Бенджамин Грэм",
        "year": 1949,
        "emoji": "📊",
        "summary": (
            "Библия стоимостного инвестирования. Грэм делит инвесторов на <b>пассивных</b> "
            "(ищут надёжность и умеренный доход) и <b>активных</b> (ищут недооценённые бумаги).\n\n"
            "Главная идея — «<b>запас прочности</b>»: покупай акции только тогда, когда их цена "
            "существенно ниже внутренней стоимости бизнеса. Этот буфер защищает от ошибок и кризисов.\n\n"
            "Аллегория <b>«мистер Рынок»</b>: рынок ежедневно предлагает купить или продать бумаги "
            "по ценам, часто не связанным с реальной ценностью. Умный инвестор использует эти колебания, "
            "а не следует за толпой."
        ),
        "takeaways": [
            "Покупай акции только с <b>запасом прочности</b> — значительно ниже внутренней стоимости",
            "<b>Мистер Рынок</b> иррационален — его ценовые колебания это возможность, а не сигнал",
            "Диверсифицируй портфель между акциями и облигациями (40–60%)",
            "Время в рынке важнее попыток угадать его движение",
            "Акция — это доля в реальном бизнесе, а не просто цифра на экране",
            "Отличай инвестиции от спекуляций — это принципиально разные занятия",
            "Дисциплина и терпение важнее интеллекта — эмоции губят портфель",
        ],
    },
    {
        "id": "one_up_wall_street",
        "title": "Метод Питера Линча",
        "author": "Питер Линч",
        "year": 1989,
        "emoji": "📈",
        "summary": (
            "Легендарный управляющий фондом Magellan (среднегодовая доходность 29,2% за 13 лет) "
            "убеждён: обычный инвестор <b>имеет преимущество</b> перед Уолл-стрит. "
            "Мы замечаем успешные компании в повседневной жизни раньше аналитиков.\n\n"
            "Линч классифицирует компании на шесть типов: <b>тихоходы</b>, <b>середнячки</b>, "
            "<b>быстроходы</b>, <b>циклические</b>, <b>восстанавливающиеся</b> и "
            "<b>компании с активами</b>. Каждый тип требует своей стратегии и горизонта.\n\n"
            "Ключевой принцип: инвестируй в то, что понимаешь. Если не можешь за две минуты "
            "объяснить, почему покупаешь акцию — не покупай."
        ),
        "takeaways": [
            "Инвестируй в компании, чьи продукты <b>видишь и понимаешь</b> в повседневной жизни",
            "<b>PEG-коэффициент</b> (P/E / темп роста) ниже 1 указывает на потенциальную недооценку",
            "Избегай «горячих» акций в «горячих» отраслях — это путь к убыткам",
            "Кэш на балансе и отсутствие долга — признаки здорового бизнеса",
            "Инсайдерские покупки акций менеджментом — позитивный сигнал",
            "1–2 тенбэггера (×10) в портфеле за карьеру — реалистичная цель",
            "Портфель из 5–10 хорошо изученных акций лучше хаотичной диверсификации",
        ],
    },
    {
        "id": "black_swan",
        "title": "Чёрный лебедь",
        "author": "Насим Николас Талеб",
        "year": 2007,
        "emoji": "🦢",
        "summary": (
            "Философский трактат о роли непредсказуемых, редких событий с колоссальными последствиями. "
            "Талеб называет их «чёрными лебедями» — никто не ожидал кризиса 2008, COVID-19, "
            "краха доткомов, но все они изменили мир.\n\n"
            "Мы живём в мире <b>Крайнистана</b> (одно событие = гигантские последствия), "
            "а не <b>Среднестана</b> (всё предсказуемо и нормально распределено). "
            "Классические финансовые модели (VaR, нормальное распределение) опасно недооценивают "
            "хвостовые риски.\n\n"
            "Решение — строить <b>антихрупкие</b> системы, которые выигрывают от неопределённости, "
            "а не просто ей противостоят."
        ),
        "takeaways": [
            "<b>Чёрные лебеди</b> — редкие непредсказуемые события, которые задним числом кажутся «очевидными»",
            "Финансовые модели с нормальным распределением опасно ошибаются в оценке хвостовых рисков",
            "Стратегия «<b>гантели</b>»: 90% в сверхнадёжных активах + 10% в высокорискованных с асимметрией",
            "<b>Антихрупкость</b>: строй системы, которые улучшаются от потрясений",
            "Диверсификация защищает от предсказуемых рисков, но не от «лебедей»",
            "«Я не знаю» честнее любой сложной прогнозной модели",
            "Не доверяй нарративам прошлого — они не предсказывают будущее",
        ],
    },
    {
        "id": "little_book_bogle",
        "title": "Руководство разумного инвестора",
        "author": "Джон Богл",
        "year": 2007,
        "emoji": "📖",
        "summary": (
            "Основатель Vanguard и создатель первого индексного фонда для частных инвесторов "
            "доказывает: большинство активных управляющих <b>не обгоняет рынок</b> на длинных "
            "горизонтах после вычета комиссий.\n\n"
            "Математически это неизбежно: рынок — совокупность всех инвесторов, "
            "и суммарно они не могут превзойти сами себя. Зато комиссии, налоги и транзакционные "
            "издержки гарантированно снижают результат каждого.\n\n"
            "Решение: <b>дешёвый индексный фонд</b> на широкий рынок. За 50 лет эта стратегия "
            "победила почти все активно управляемые фонды. Каждый сэкономленный рубль комиссий — "
            "дополнительная прибыль."
        ),
        "takeaways": [
            "Покупай <b>весь рынок через индексный фонд</b> — не пытайся выбирать акции",
            "Комиссии — гарантированный убыток. Ищи фонды с TER < 0,1%",
            "<b>Сложный процент</b> работает против тебя когда платишь комиссию, и на тебя когда инвестируешь",
            "Реинвестируй все дивиденды — мощнейший ускоритель накопления капитала",
            "Долгосрочное инвестирование побеждает попытки угадать движение рынка",
            "Держи разумную долю облигаций для снижения волатильности",
            "Не проверяй котировки ежедневно — частота проверок провоцирует импульсивные решения",
        ],
    },
    {
        "id": "random_walk",
        "title": "Случайная прогулка по Уолл-стрит",
        "author": "Бёртон Мэлкил",
        "year": 1973,
        "emoji": "🎲",
        "summary": (
            "Классика, выдержавшая более 12 изданий. Мэлкил защищает <b>гипотезу эффективного рынка</b>: "
            "цены акций уже отражают всю доступную информацию, поэтому систематически обгонять "
            "рынок невозможно.\n\n"
            "Ни <b>фундаментальный</b> (оценка бизнеса), ни <b>технический</b> (графики и паттерны) "
            "анализ не дают стабильного преимущества. Это подтверждено историческими данными.\n\n"
            "Мэлкил разбирает исторические пузыри (тюльпаномания, South Sea, доткомы) и объясняет "
            "психологические ловушки: иррациональное изобилие, стадный инстинкт, самонадеянность. "
            "Вывод: индексное инвестирование оптимально для большинства."
        ),
        "takeaways": [
            "Рынок <b>эффективен</b>: цены уже отражают публичную информацию",
            "Технический анализ не даёт статистически значимого преимущества",
            "Диверсификация снижает риск без жертвы доходностью — главный бесплатный обед",
            "Усреднение (DCA) — регулярные покупки в рост и в падение снижают влияние волатильности",
            "Налоги и комиссии могут съесть большую часть доходности",
            "Молодые инвесторы могут держать больше акций, пожилые — облигаций",
            "История пузырей повторяется: не поддавайся эйфории «новой эры»",
        ],
    },
    {
        "id": "rich_dad",
        "title": "Богатый папа, бедный папа",
        "author": "Роберт Кийосаки",
        "year": 1997,
        "emoji": "💰",
        "summary": (
            "Самая продаваемая книга по личным финансам. Кийосаки противопоставляет два типа мышления: "
            "«<b>бедный папа</b>» живёт на зарплату и тратит всё, «<b>богатый папа</b>» — "
            "заставляет деньги работать на себя.\n\n"
            "Центральная идея: богатые <b>не работают за деньги</b> — деньги работают на них. "
            "<b>Актив</b> приносит деньги в карман, <b>пассив</b> — забирает. "
            "Собственный дом с ипотекой — пассив, а не актив, как принято считать.\n\n"
            "Выход из «крысиных бегов» (работа → зарплата → налоги → расходы → снова работа) — "
            "создание источников пассивного дохода через бизнес и инвестиции."
        ),
        "takeaways": [
            "<b>Актив</b> — приносит деньги. <b>Пассив</b> — забирает. Покупай активы, а не пассивы",
            "Сначала <b>плати себе</b>: сначала инвестируй, потом трать остаток",
            "Финансовая грамотность важнее высокой зарплаты",
            "Создавай источники <b>пассивного дохода</b>: недвижимость, акции, бизнес",
            "Страх и жадность управляют большинством финансовых решений — управляй ими",
            "Корпорации и налоговые знания — инструменты богатых",
            "Работа по найму — лишь старт для накопления капитала, а не конечная цель",
        ],
    },
    {
        "id": "buffett_way",
        "title": "Путь Уоррена Баффета",
        "author": "Роберт Хагстром",
        "year": 1994,
        "emoji": "🏆",
        "summary": (
            "Детальный разбор инвестиционной философии самого известного инвестора мира. "
            "Баффет называет себя «<b>на 85% Грэм и 15% Фишер</b>»: от Грэма — запас прочности "
            "и дисциплина, от Фишера — умение оценивать качество бизнеса.\n\n"
            "Баффет ищет компании с широким <b>экономическим рвом</b> (moat): брендом, "
            "сетевым эффектом, патентами или преимуществами по издержкам. "
            "Он готов платить справедливую цену за отличный бизнес, а не искать дешёвые «окурки».\n\n"
            "Результат — концентрированный портфель из немногих компаний с конкурентными "
            "преимуществами, удерживаемых десятилетиями."
        ),
        "takeaways": [
            "Инвестируй только в бизнес в пределах своего <b>круга компетентности</b>",
            "Ищи <b>экономический ров</b> — конкурентное преимущество, которое сложно скопировать",
            "Лучше <b>отличный бизнес по справедливой цене</b>, чем плохой по дешёвой",
            "Честный, компетентный менеджмент, ориентированный на акционеров — критически важен",
            "Концентрированный портфель лучших идей превосходит хаотичную диверсификацию",
            "Держи акции долго — «Любимый горизонт Баффета — навсегда»",
            "<b>Жадничай когда другие боятся, бойся когда другие жадничают</b>",
        ],
    },
    {
        "id": "stocks_long_run",
        "title": "Акции на длинных дистанциях",
        "author": "Джереми Сигел",
        "year": 1994,
        "emoji": "📉",
        "summary": (
            "Фундаментальный труд на данных за 200+ лет. Сигел доказывает: акции на горизонте 20+ лет "
            "<b>неизменно обгоняют</b> облигации, золото и наличные по реальной доходности.\n\n"
            "Несмотря на все кризисы — Великую депрессию, мировые войны, стагфляцию 70-х, кризис 2008 — "
            "диверсифицированный портфель акций восстанавливался и рос. Реальная доходность акций США: "
            "около <b>6,8% годовых</b> — существенно выше любого другого класса активов.\n\n"
            "Дивиденды обеспечивают 40–50% суммарной доходности. Стоимостные акции (низкий P/E) "
            "исторически обгоняли рынок."
        ),
        "takeaways": [
            "На горизонте 20+ лет <b>акции всегда обгоняли</b> все альтернативы",
            "Дивиденды дают 40–50% суммарной доходности — <b>обязательно реинвестируй</b>",
            "Краткосрочные кризисы — неизбежная цена долгосрочной доходности, паника стоит дорого",
            "Глобальная диверсификация снижает страновые риски",
            "Акции с низким P/E (стоимостные) исторически обгоняли рынок",
            "Инфляция — главный враг облигаций и депозитов, но не акций",
            "Начинай инвестировать <b>как можно раньше</b> — каждое упущенное десятилетие обходится дорого",
        ],
    },
]

_BOOK_INDEX = {b["id"]: b for b in POPULAR_BOOKS}

# ── Supported book formats ────────────────────────────────────────────────────

_SUPPORTED_BOOK_EXTS = {"pdf", "docx", "doc", "fb2", "epub"}


def _extract_fb2(file_bytes: bytes) -> str:
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(file_bytes)
    except ET.ParseError:
        try:
            root = ET.fromstring(file_bytes.decode("cp1251").encode("utf-8"))
        except Exception:
            return ""
    texts = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag in ("p", "v", "subtitle") and elem.text and elem.text.strip():
            texts.append(elem.text.strip())
        if elem.tail and elem.tail.strip():
            texts.append(elem.tail.strip())
    return "\n".join(texts)[:20000]


def _extract_epub(file_bytes: bytes) -> str:
    import zipfile
    from html.parser import HTMLParser

    class _TP(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []
            self._skip = False

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self._skip = True

        def handle_endtag(self, tag):
            if tag in ("script", "style"):
                self._skip = False

        def handle_data(self, data):
            if not self._skip and data.strip():
                self.parts.append(data.strip())

    parts = []
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
            html_files = sorted(
                n for n in zf.namelist()
                if n.endswith((".html", ".xhtml", ".htm"))
            )
            for name in html_files:
                content = zf.read(name).decode("utf-8", errors="replace")
                tp = _TP()
                tp.feed(content)
                parts.extend(tp.parts)
    except Exception:
        pass
    return "\n".join(parts)[:20000]


# ── Keyboards ─────────────────────────────────────────────────────────────────

def _lit_main_kb():
    b = InlineKeyboardBuilder()
    b.button(text="📖 Анализ книги", callback_data="lit:analyze_book")
    b.button(text="📚 Популярные книги", callback_data="lit:popular_books")
    b.button(text="🧠 Закрепить знания", callback_data="lit:quiz")
    b.button(text="◀️ Главное меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _popular_books_kb():
    b = InlineKeyboardBuilder()
    for book in POPULAR_BOOKS:
        b.button(
            text=f"{book['emoji']} {book['title']} — {book['author']}",
            callback_data=f"lit:book:{book['id']}",
        )
    b.button(text="◀️ Назад", callback_data="lit:menu")
    b.adjust(1)
    return b.as_markup()


def _book_detail_kb(book_id: str):
    b = InlineKeyboardBuilder()
    b.button(text="🧠 Тест по этой книге", callback_data=f"lit:quiz_book:{book_id}")
    b.button(text="◀️ К списку книг", callback_data="lit:popular_books")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _quiz_books_kb():
    b = InlineKeyboardBuilder()
    for book in POPULAR_BOOKS:
        b.button(text=f"{book['emoji']} {book['title']}", callback_data=f"lit:quiz_book:{book['id']}")
    b.button(text="◀️ Назад", callback_data="lit:menu")
    b.adjust(1)
    return b.as_markup()


def _quiz_options_kb():
    b = InlineKeyboardBuilder()
    b.button(text="A", callback_data="lit:quiz_ans:A")
    b.button(text="B", callback_data="lit:quiz_ans:B")
    b.button(text="C", callback_data="lit:quiz_ans:C")
    b.button(text="D", callback_data="lit:quiz_ans:D")
    b.adjust(4)
    return b.as_markup()


# ── Admin check ───────────────────────────────────────────────────────────────

def _is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


# ── Helpers ────────────────────────────────────────────────────────────────────

def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


def _format_question(q: dict, idx: int, total: int) -> str:
    return (
        f"❓ <b>Вопрос {idx + 1} из {total}</b>\n\n"
        f"{q['question']}\n\n"
        f"<b>A)</b> {q['A']}\n"
        f"<b>B)</b> {q['B']}\n"
        f"<b>C)</b> {q['C']}\n"
        f"<b>D)</b> {q['D']}"
    )


def _split_text(text: str, limit: int = 4000) -> list[str]:
    chunks = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split = text.rfind("\n\n", 0, limit)
        if split < 200:
            split = text.rfind("\n", 0, limit)
        if split < 100:
            split = limit
        chunks.append(text[:split])
        text = text[split:].lstrip("\n")
    return chunks


# ── Main menu ─────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "lit:menu")
async def lit_menu(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("🚧 Раздел в разработке — скоро появится!", show_alert=True)
        return
    await state.clear()
    await state.set_state(Literature.main_menu)
    await callback.message.edit_text(
        "📚 <b>Литература</b>\n\nВыберите действие:",
        parse_mode="HTML",
        reply_markup=_lit_main_kb(),
    )
    await callback.answer()


# ── Analyze book ──────────────────────────────────────────────────────────────

@router.callback_query(F.data == "lit:analyze_book")
async def lit_analyze_book_prompt(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("❌ Раздел только для администраторов.", show_alert=True)
        return
    await state.set_state(Literature.waiting_book_file)
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="lit:menu")
    b.adjust(1)
    await callback.message.edit_text(
        "📖 <b>Анализ книги</b>\n\n"
        "Пришлите файл книги в одном из форматов:\n"
        "• PDF\n• Word (.docx)\n• FB2\n• EPUB\n\n"
        "<i>Бот прочитает книгу и выдаст краткое содержание, ключевые идеи и выводы — "
        "как будто вы сами её прочитали.</i>",
        parse_mode="HTML",
        reply_markup=b.as_markup(),
    )
    await callback.answer()


@router.message(Literature.waiting_book_file, F.document)
async def lit_receive_book(message: Message, state: FSMContext, bot: Bot):
    if not _is_admin(message.from_user.id):
        return
    doc = message.document
    fname = doc.file_name or "book"
    ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""

    if ext not in _SUPPORTED_BOOK_EXTS:
        b = InlineKeyboardBuilder()
        b.button(text="◀️ Назад", callback_data="lit:menu")
        b.adjust(1)
        await message.answer(
            f"❌ Формат <code>.{ext}</code> не поддерживается.\n\n"
            f"Поддерживаю: PDF, Word (.docx), FB2, EPUB",
            parse_mode="HTML",
            reply_markup=b.as_markup(),
        )
        return

    status = await message.answer(f"⏳ Читаю <b>{fname}</b>...", parse_mode="HTML")

    try:
        file = await bot.get_file(doc.file_id)
        buf = io.BytesIO()
        await bot.download_file(file.file_path, buf)
        file_bytes = buf.getvalue()
    except Exception as e:
        await status.edit_text(f"❌ Не удалось скачать файл: {e}")
        return

    try:
        await status.edit_text("💭 Анализирую книгу...")
        if ext == "pdf" or (doc.mime_type or "").endswith("pdf"):
            question = (
                "Проанализируй эту книгу подробно. Структурируй ответ:\n"
                "1. Краткое содержание (3-4 абзаца)\n"
                "2. Ключевые концепции (5-7 пунктов)\n"
                "3. Основные выводы для инвестора (5-7 пунктов)\n"
                "4. Практическое применение в работе банковского сотрудника\n"
                "5. Кому рекомендована эта книга\n\n"
                "Используй HTML-теги <b> и <i>."
            )
            result = await teacher_chat_with_pdf([], file_bytes, fname, question)
        elif ext in ("docx", "doc"):
            from handlers.teacher import _extract_docx
            text = _extract_docx(file_bytes)
            if not text.strip():
                await status.edit_text("❌ Документ пустой или не содержит текста.")
                return
            result = await analyze_book_content(text, fname)
        elif ext == "fb2":
            text = _extract_fb2(file_bytes)
            if not text.strip():
                await status.edit_text("❌ Не удалось извлечь текст из FB2.")
                return
            result = await analyze_book_content(text, fname)
        elif ext == "epub":
            text = _extract_epub(file_bytes)
            if not text.strip():
                await status.edit_text("❌ Не удалось извлечь текст из EPUB.")
                return
            result = await analyze_book_content(text, fname)
        else:
            await status.edit_text("❌ Неподдерживаемый формат.")
            return
    except Exception as e:
        await status.edit_text(f"❌ Ошибка анализа: {e}")
        return

    await status.delete()

    b = InlineKeyboardBuilder()
    b.button(text="◀️ К литературе", callback_data="lit:menu")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(1)

    chunks = _split_text(result)
    for i, chunk in enumerate(chunks):
        await message.answer(
            chunk,
            parse_mode="HTML",
            reply_markup=b.as_markup() if i == len(chunks) - 1 else None,
        )


@router.message(Literature.waiting_book_file, ~F.document)
async def lit_book_wrong_input(message: Message):
    await message.answer(
        "📎 Пожалуйста, отправьте файл книги (PDF, DOCX, FB2 или EPUB).",
        parse_mode="HTML",
    )


# ── Popular books ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "lit:popular_books")
async def lit_popular_books(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("❌ Раздел только для администраторов.", show_alert=True)
        return
    await callback.message.edit_text(
        "📚 <b>Популярные инвестиционные книги</b>\n\n"
        "Выберите книгу — получите краткое содержание и ключевые выводы:",
        parse_mode="HTML",
        reply_markup=_popular_books_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lit:book:"))
async def lit_book_detail(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("❌ Раздел только для администраторов.", show_alert=True)
        return
    book_id = callback.data[len("lit:book:"):]
    book = _BOOK_INDEX.get(book_id)
    if not book:
        await callback.answer("Книга не найдена.", show_alert=True)
        return

    takeaways = "\n".join(f"• {t}" for t in book["takeaways"])
    text = (
        f"{book['emoji']} <b>{book['title']}</b>\n"
        f"<i>{book['author']}, {book['year']}</i>\n\n"
        f"{book['summary']}\n\n"
        f"<b>🎯 Ключевые выводы:</b>\n{takeaways}"
    )

    try:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_book_detail_kb(book_id))
    except Exception:
        await callback.message.delete()
        await callback.message.answer(text, parse_mode="HTML", reply_markup=_book_detail_kb(book_id))
    await callback.answer()


# ── Quiz ──────────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "lit:quiz")
async def lit_quiz_choose_book(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("❌ Раздел только для администраторов.", show_alert=True)
        return
    await state.set_state(Literature.choosing_quiz_book)
    await callback.message.edit_text(
        "🧠 <b>Закрепить знания</b>\n\n"
        "Выберите книгу для тестирования — 20 вопросов с объяснениями:",
        parse_mode="HTML",
        reply_markup=_quiz_books_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lit:quiz_book:"))
async def lit_quiz_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("❌ Раздел только для администраторов.", show_alert=True)
        return
    book_id = callback.data[len("lit:quiz_book:"):]
    book = _BOOK_INDEX.get(book_id)
    if not book:
        await callback.answer("Книга не найдена.", show_alert=True)
        return

    await callback.answer()
    status = await callback.message.edit_text(
        f"⏳ Генерирую тест по книге «{book['title']}»...\n"
        f"<i>Займёт около 30 секунд</i>",
        parse_mode="HTML",
    )

    summary_plain = _strip_tags(book["summary"])
    takeaways_plain = "\n".join(f"- {_strip_tags(t)}" for t in book["takeaways"])
    quiz_material = f"Краткое содержание:\n{summary_plain}\n\nКлючевые выводы:\n{takeaways_plain}"

    try:
        questions = await generate_book_quiz(book["title"], book["author"], quiz_material)
    except Exception as e:
        await status.edit_text(
            f"❌ Не удалось сгенерировать тест: {e}\n\nПопробуйте ещё раз.",
            reply_markup=_lit_main_kb(),
        )
        return

    if not questions or len(questions) < 5:
        await status.edit_text(
            "❌ Не удалось сгенерировать вопросы. Попробуйте ещё раз.",
            reply_markup=_lit_main_kb(),
        )
        return

    await state.set_state(Literature.in_quiz)
    await state.update_data(
        quiz_book_id=book_id,
        quiz_book_title=book["title"],
        quiz_questions=questions,
        quiz_idx=0,
        quiz_score=0,
    )

    q = questions[0]
    await status.edit_text(
        _format_question(q, 0, len(questions)),
        parse_mode="HTML",
        reply_markup=_quiz_options_kb(),
    )


@router.callback_query(Literature.in_quiz, F.data.startswith("lit:quiz_ans:"))
async def lit_quiz_answer(callback: CallbackQuery, state: FSMContext):
    answer = callback.data[len("lit:quiz_ans:"):]
    data = await state.get_data()
    questions = data.get("quiz_questions", [])
    idx = data.get("quiz_idx", 0)
    score = data.get("quiz_score", 0)
    total = len(questions)

    if idx >= total:
        await callback.answer()
        return

    q = questions[idx]
    correct = q.get("correct", "A")
    explanation = q.get("explanation", "")

    is_correct = answer == correct
    if is_correct:
        score += 1

    new_idx = idx + 1
    await state.update_data(quiz_idx=new_idx, quiz_score=score)

    if is_correct:
        result_text = f"✅ <b>Верно!</b>\n\n<i>{explanation}</i>"
    else:
        correct_text = q.get(correct, "")
        user_text = q.get(answer, "")
        result_text = (
            f"❌ <b>Неверно.</b>\n\n"
            f"Ваш ответ: <b>{answer})</b> {user_text}\n"
            f"Правильный ответ: <b>{correct})</b> {correct_text}\n\n"
            f"<i>{explanation}</i>"
        )

    if new_idx >= total:
        b = InlineKeyboardBuilder()
        b.button(text="📊 Результаты", callback_data="lit:quiz_results")
        b.adjust(1)
        await callback.message.edit_text(result_text, parse_mode="HTML", reply_markup=b.as_markup())
    else:
        b = InlineKeyboardBuilder()
        b.button(text=f"➡️ Вопрос {new_idx + 1}", callback_data="lit:quiz_next")
        b.adjust(1)
        await callback.message.edit_text(result_text, parse_mode="HTML", reply_markup=b.as_markup())

    await callback.answer("✅ Верно!" if is_correct else "❌ Неверно!")


@router.callback_query(Literature.in_quiz, F.data == "lit:quiz_next")
async def lit_quiz_next(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    questions = data.get("quiz_questions", [])
    idx = data.get("quiz_idx", 0)
    total = len(questions)

    if idx >= total:
        await callback.answer()
        return

    q = questions[idx]
    await callback.message.edit_text(
        _format_question(q, idx, total),
        parse_mode="HTML",
        reply_markup=_quiz_options_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "lit:quiz_results")
async def lit_quiz_results(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    score = data.get("quiz_score", 0)
    questions = data.get("quiz_questions", [])
    total = len(questions)
    book_title = data.get("quiz_book_title", "")
    book_id = data.get("quiz_book_id", "")

    pct = round(score / total * 100) if total else 0
    bar_filled = round(pct / 10)
    bar = "█" * bar_filled + "░" * (10 - bar_filled)

    if pct >= 90:
        grade = "🏆 Отличный результат!"
        comment = "Вы отлично знаете материал этой книги!"
    elif pct >= 70:
        grade = "👍 Хороший результат!"
        comment = "Основные концепции усвоены. Можно углубить знания."
    elif pct >= 50:
        grade = "📚 Неплохо!"
        comment = "Рекомендуем ещё раз изучить ключевые концепции."
    else:
        grade = "📖 Нужно повторить материал"
        comment = "Рекомендуем перечитать краткое содержание и выводы."

    text = (
        f"📊 <b>Результаты теста</b>\n"
        f"<i>«{book_title}»</i>\n\n"
        f"Правильных ответов: <b>{score} из {total}</b>\n"
        f"[{bar}] {pct}%\n\n"
        f"{grade}\n{comment}"
    )

    b = InlineKeyboardBuilder()
    b.button(text="🔄 Пройти ещё раз", callback_data=f"lit:quiz_book:{book_id}")
    b.button(text="📚 Другая книга", callback_data="lit:quiz")
    b.button(text="◀️ К литературе", callback_data="lit:menu")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(1)

    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=b.as_markup())
    await callback.answer()
    await state.clear()
