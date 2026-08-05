import io
import re
from urllib.parse import urlparse

import aiohttp
from bs4 import BeautifulSoup
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from states.teacher import Teacher
from services.claude import teacher_chat, teacher_chat_with_pdf
from services.whisper import transcribe_voice
from services.db import log_teacher_file, log_voice_message

router = Router()

_URL_RE = re.compile(r'https?://[^\s<>"\']+')
_SUPPORTED_EXTS = {'pdf', 'docx', 'doc', 'xlsx', 'xls', 'pptx'}

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

_PLAYWRIGHT_AVAILABLE = True
try:
    from playwright.async_api import async_playwright
    from playwright_stealth import Stealth
except ImportError:
    _PLAYWRIGHT_AVAILABLE = False


def _teacher_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🗑 Очистить историю", callback_data="teacher:clear")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(2)
    return b.as_markup()


def _after_doc_kb():
    b = InlineKeyboardBuilder()
    b.button(text="❓ Задать вопрос по файлу", callback_data="teacher:ask_doc")
    b.button(text="🗑 Очистить историю", callback_data="teacher:clear")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _blocked_url_kb():
    b = InlineKeyboardBuilder()
    b.button(text="📋 Вставить текст статьи", callback_data="teacher:url_paste")
    b.button(text="💡 Объяснить тему по заголовку", callback_data="teacher:url_explain")
    b.button(text="❓ Задать вопрос по теме", callback_data="teacher:url_question")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(1)
    return b.as_markup()


def _split_html_safe(text: str, limit: int = 4000) -> list[str]:
    """Split text at paragraph/line boundaries, never inside an HTML tag."""
    chunks = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split = text.rfind('\n\n', 0, limit)
        if split < 300:
            split = text.rfind('\n', 0, limit)
        if split < 100:
            split = limit
        chunk = text[:split]
        # Back up if we're inside an unclosed tag
        last_open = chunk.rfind('<')
        last_close = chunk.rfind('>')
        if last_open > last_close:
            split = last_open
            chunk = text[:split]
        chunks.append(chunk)
        text = text[split:].lstrip('\n')
    return chunks


async def _send_long(message: Message, text: str, **kwargs):
    """Send text split into Telegram-safe chunks; keyboard only on last chunk."""
    chunks = _split_html_safe(text)
    reply_markup = kwargs.pop('reply_markup', None)

    for i, chunk in enumerate(chunks):
        is_last = (i == len(chunks) - 1)
        try:
            await message.answer(chunk, reply_markup=reply_markup if is_last else None, **kwargs)
        except Exception:
            plain = re.sub(r'<[^>]+>', '', chunk)
            await message.answer(plain, reply_markup=reply_markup if is_last else None)


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'aside', 'noscript']):
        tag.decompose()
    text = soup.get_text(separator='\n', strip=True)
    return re.sub(r'\n{3,}', '\n\n', text)[:15000]


def _topic_from_url(url: str) -> str:
    """Extract human-readable topic from URL slug."""
    try:
        path = urlparse(url).path.rstrip('/')
        slug = path.split('/')[-1]
        return slug.replace('-', ' ').replace('_', ' ').strip() or url
    except Exception:
        return url


async def _fetch_url_aiohttp(url: str) -> str | None:
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(headers=_BROWSER_HEADERS) as session:
            async with session.get(url, timeout=timeout, allow_redirects=True) as resp:
                if resp.status != 200:
                    return None
                html = await resp.text(errors='replace')
        result = _html_to_text(html)
        return result if len(result) > 200 else None
    except Exception:
        return None


async def _fetch_url_playwright(url: str) -> str | None:
    if not _PLAYWRIGHT_AVAILABLE:
        return None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            )
            context = await browser.new_context(
                user_agent=_BROWSER_HEADERS["User-Agent"],
                locale="ru-RU",
                viewport={"width": 1280, "height": 900},
            )
            page = await context.new_page()
            await Stealth().apply_stealth_async(page)
            await page.goto(url, timeout=25000, wait_until='domcontentloaded')
            await page.wait_for_timeout(2000)
            content = await page.content()
            await browser.close()
        result = _html_to_text(content)
        return result if len(result) > 200 else None
    except Exception:
        return None


async def _fetch_url(url: str) -> str | None:
    text = await _fetch_url_aiohttp(url)
    if text:
        return text
    return await _fetch_url_playwright(url)


def _extract_docx(file_bytes: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(file_bytes))
    parts = []
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(' | '.join(cells))
    return '\n'.join(parts)


def _extract_xlsx(file_bytes: bytes) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    parts = []
    for sheet in wb.worksheets:
        parts.append(f"=== Лист: {sheet.title} ===")
        for row in sheet.iter_rows():
            cells = [str(c.value) for c in row if c.value is not None]
            if cells:
                parts.append(' | '.join(cells))
    return '\n'.join(parts)


def _extract_pptx(file_bytes: bytes) -> str:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(file_bytes))
    parts = []
    for i, slide in enumerate(prs.slides, 1):
        slide_texts = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                slide_texts.append(shape.text.strip())
        if slide_texts:
            parts.append(f"=== Слайд {i} ===\n" + '\n'.join(slide_texts))
    return '\n\n'.join(parts)


# ── Entry / clear ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "teacher:start")
async def teacher_start(callback: CallbackQuery, state: FSMContext):
    prev = await state.get_data()
    bank, segment = prev.get("bank"), prev.get("segment")
    await state.clear()
    await state.update_data(bank=bank, segment=segment, t_history=[])
    await state.set_state(Teacher.in_chat)
    await callback.message.edit_text(
        "👨‍🏫 <b>Режим Учителя</b>\n\n"
        "Задавайте любые вопросы по фондовому рынку, инвестициям и макроэкономике. "
        "Получите подробный ответ с объяснениями и примерами.\n\n"
        "Я запоминаю весь диалог и учитываю ваши ошибки.\n\n"
        "Также принимаю:\n"
        "📄 <b>Файлы</b> — PDF, Excel (.xlsx), Word (.docx), PowerPoint (.pptx)\n"
        "🔗 <b>Ссылки</b> — пришлите URL статьи и задайте вопрос\n"
        "🎙 <b>Голосовые</b> — спросите голосом\n\n"
        "<i>Просто напишите вопрос или пришлите файл.</i>",
        parse_mode="HTML",
        reply_markup=_teacher_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "teacher:clear")
async def teacher_clear(callback: CallbackQuery, state: FSMContext):
    prev = await state.get_data()
    bank, segment = prev.get("bank"), prev.get("segment")
    await state.set_state(Teacher.in_chat)
    await state.update_data(bank=bank, segment=segment, t_history=[],
                            t_pending_url=None, t_paste_mode=False)
    await callback.message.edit_text(
        "🗑 <b>История диалога очищена</b>\n\nЗадайте новый вопрос:",
        parse_mode="HTML",
        reply_markup=_teacher_kb(),
    )
    await callback.answer("История очищена")


# ── Ask question about uploaded doc ──────────────────────────────────────────

@router.callback_query(Teacher.in_chat, F.data == "teacher:ask_doc")
async def teacher_ask_doc(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_reply_markup(reply_markup=_teacher_kb())
    await callback.message.answer(
        "❓ <b>Задайте вопрос по файлу</b>\n\n"
        "Напишите вопрос — отвечу на основе содержимого документа.",
        parse_mode="HTML",
    )
    await callback.answer()


# ── Blocked URL options ───────────────────────────────────────────────────────

@router.callback_query(Teacher.in_chat, F.data == "teacher:url_paste")
async def url_opt_paste(callback: CallbackQuery, state: FSMContext):
    await state.update_data(t_paste_mode=True)
    await callback.message.edit_text(
        "📋 <b>Вставьте текст статьи</b>\n\n"
        "Скопируйте и пришлите текст материала — дам подробный разбор с контекстом и выводами.",
        parse_mode="HTML",
        reply_markup=_teacher_kb(),
    )
    await callback.answer()


@router.callback_query(Teacher.in_chat, F.data == "teacher:url_explain")
async def url_opt_explain(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    url = data.get('t_pending_url', '')
    topic = _topic_from_url(url)
    history: list = list(data.get("t_history", []))

    await callback.message.edit_text("💭 Разбираю тему по заголовку...")

    question = (
        f"Объясни тему: «{topic}».\n"
        f"Это заголовок финансовой статьи. Дай подробный разбор:\n"
        f"— что происходит и почему это важно\n"
        f"— макроэкономический контекст\n"
        f"— последствия для финансовых рынков\n"
        f"— практическое значение для банковских сотрудников и их клиентов"
    )
    try:
        answer = await teacher_chat(history + [{"role": "user", "content": question}])
    except Exception as e:
        await callback.message.edit_text(f"❌ Ошибка: {e}")
        return

    history.append({"role": "user", "content": f"Объясни тему: {topic}"})
    history.append({"role": "assistant", "content": answer})
    await state.update_data(t_history=history[-30:], t_pending_url=None)

    await callback.message.delete()
    await _send_long(callback.message, answer, parse_mode="HTML", reply_markup=_teacher_kb())


@router.callback_query(Teacher.in_chat, F.data == "teacher:url_question")
async def url_opt_question(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    topic = _topic_from_url(data.get('t_pending_url', ''))
    await callback.message.edit_text(
        f"❓ <b>Задайте вопрос по теме</b>\n\n"
        f"Тема: <i>{topic}</i>\n\n"
        f"Напишите конкретный вопрос — отвечу подробно.",
        parse_mode="HTML",
        reply_markup=_teacher_kb(),
    )
    await callback.answer()


# ── Voice ─────────────────────────────────────────────────────────────────────

@router.message(Teacher.in_chat, F.voice | F.audio)
async def teacher_voice(message: Message, state: FSMContext, bot: Bot):
    voice = message.voice or message.audio
    thinking = await message.answer("🎙 Распознаю голос...")
    try:
        file = await bot.get_file(voice.file_id)
        buf = io.BytesIO()
        await bot.download_file(file.file_path, buf)
        text = await transcribe_voice(buf.getvalue())
    except Exception as e:
        await thinking.delete()
        await message.answer(f"❌ Не удалось распознать голос: {e}")
        return
    await thinking.delete()
    if not text:
        await message.answer("❌ Не удалось распознать речь. Попробуйте текстом.")
        return
    await log_voice_message(message.from_user.id, None, voice.file_id, text)
    await message.answer(f"🎙 <i>Распознано:</i> {text}", parse_mode="HTML")
    await _process_text_question(message, state, text)


# ── Document ──────────────────────────────────────────────────────────────────

@router.message(Teacher.in_chat, F.document)
async def teacher_document(message: Message, state: FSMContext, bot: Bot):
    doc = message.document
    fname = doc.file_name or "document"
    ext = fname.rsplit('.', 1)[-1].lower() if '.' in fname else ''
    question = (message.caption or "").strip() or (
        "Проанализируй этот документ подробно. "
        "Дай детальный разбор содержимого, ключевые выводы и практические рекомендации."
    )

    if ext not in _SUPPORTED_EXTS:
        await message.answer(
            f"❌ Формат <code>.{ext}</code> не поддерживается.\n\n"
            f"Поддерживаю: PDF, Excel (.xlsx), Word (.docx), PowerPoint (.pptx)",
            parse_mode="HTML",
        )
        return

    status = await message.answer(f"⏳ Читаю файл <b>{fname}</b>...", parse_mode="HTML")

    try:
        file = await bot.get_file(doc.file_id)
        buf = io.BytesIO()
        await bot.download_file(file.file_path, buf)
        file_bytes = buf.getvalue()
    except Exception as e:
        await status.delete()
        await message.answer(f"❌ Не удалось скачать файл: {e}")
        return

    await log_teacher_file(message.from_user.id, doc.file_id, fname, ext)

    data = await state.get_data()
    history: list = list(data.get("t_history", []))

    try:
        if ext == 'pdf' or (doc.mime_type or '').endswith('pdf'):
            await status.edit_text("💭 Анализирую PDF...")
            answer = await teacher_chat_with_pdf(history, file_bytes, fname, question)
            user_msg = f"[PDF: {fname}] {question}"
        elif ext in ('docx', 'doc'):
            await status.edit_text("💭 Читаю документ Word...")
            extracted = _extract_docx(file_bytes)
            if not extracted.strip():
                await status.delete()
                await message.answer("❌ Документ пустой или не содержит текста.")
                return
            user_msg = (
                f"Пользователь прислал документ Word «{fname}».\n\n"
                f"Содержимое:\n{extracted[:20000]}\n\nЗапрос: {question}"
            )
            answer = await teacher_chat(history + [{"role": "user", "content": user_msg}])
            user_msg = f"[Word: {fname}] {question}"
        elif ext in ('xlsx', 'xls'):
            await status.edit_text("💭 Анализирую таблицу Excel...")
            extracted = _extract_xlsx(file_bytes)
            if not extracted.strip():
                await status.delete()
                await message.answer("❌ Таблица пустая или не содержит данных.")
                return
            user_msg = (
                f"Пользователь прислал таблицу Excel «{fname}».\n\n"
                f"Данные:\n{extracted[:20000]}\n\nЗапрос: {question}"
            )
            answer = await teacher_chat(history + [{"role": "user", "content": user_msg}])
            user_msg = f"[Excel: {fname}] {question}"
        elif ext == 'pptx':
            await status.edit_text("💭 Читаю презентацию...")
            extracted = _extract_pptx(file_bytes)
            if not extracted.strip():
                await status.delete()
                await message.answer("❌ Презентация пустая или не содержит текста.")
                return
            user_msg = (
                f"Пользователь прислал презентацию PowerPoint «{fname}».\n\n"
                f"Слайды:\n{extracted[:20000]}\n\nЗапрос: {question}"
            )
            answer = await teacher_chat(history + [{"role": "user", "content": user_msg}])
            user_msg = f"[PPTX: {fname}] {question}"
        else:
            await status.delete()
            await message.answer("❌ Неподдерживаемый формат.")
            return
    except ImportError as e:
        await status.delete()
        missing = str(e).split("'")[-2] if "'" in str(e) else str(e)
        await message.answer(
            f"❌ Библиотека <code>{missing}</code> не установлена. Обратитесь к администратору.",
            parse_mode="HTML",
        )
        return
    except Exception as e:
        await status.delete()
        await message.answer(f"❌ Ошибка при обработке файла: {e}")
        return

    await status.delete()
    history.append({"role": "user", "content": user_msg})
    history.append({"role": "assistant", "content": answer})
    await state.update_data(t_history=history[-30:])
    await _send_long(message, answer, parse_mode="HTML", reply_markup=_after_doc_kb())


# ── Text ──────────────────────────────────────────────────────────────────────

@router.message(Teacher.in_chat, F.text)
async def teacher_text(message: Message, state: FSMContext):
    await _process_text_question(message, state, message.text.strip())


async def _process_text_question(message: Message, state: FSMContext, text: str):
    data = await state.get_data()
    history: list = list(data.get("t_history", []))

    # User chose "paste article text" after a blocked URL
    if data.get('t_paste_mode'):
        await state.update_data(t_paste_mode=False, t_pending_url=None)
        pending_url = data.get('t_pending_url', '')
        api_content = (
            f"Пользователь вставил текст статьи"
            + (f" по ссылке {pending_url}" if pending_url else "")
            + f":\n\n{text}\n\nПроанализируй подробно: ключевые тезисы, "
            f"макроэкономический контекст, практическое значение для банковских сотрудников."
        )
        thinking = await message.answer("💭 Анализирую статью...")
        try:
            answer = await teacher_chat(history + [{"role": "user", "content": api_content}])
        except Exception as e:
            await thinking.delete()
            await message.answer(f"❌ Ошибка: {e}")
            return
        await thinking.delete()
        history.append({"role": "user", "content": f"[Текст статьи]: {text[:80]}…"})
        history.append({"role": "assistant", "content": answer})
        await state.update_data(t_history=history[-30:])
        await _send_long(message, answer, parse_mode="HTML", reply_markup=_teacher_kb())
        return

    # Detect URLs in message
    urls = _URL_RE.findall(text)
    api_content = text

    if urls:
        status = await message.answer("🔗 Читаю страницу по ссылке...")
        fetched_parts = []
        failed_url = None

        for url in urls[:2]:
            page_text = await _fetch_url(url)
            if page_text:
                fetched_parts.append(f"Содержимое страницы {url}:\n{page_text}")
            else:
                failed_url = url

        await status.delete()

        if fetched_parts:
            # At least one URL loaded successfully
            api_content = (
                "Пользователь прислал ссылку и задал вопрос.\n\n"
                + "\n\n".join(fetched_parts)
                + f"\n\nЗапрос пользователя: {text}"
            )
        else:
            # All URLs blocked — show options, don't call Claude
            await state.update_data(t_pending_url=failed_url or urls[0])
            topic = _topic_from_url(failed_url or urls[0])
            await message.answer(
                f"⚠️ <b>Сайт блокирует автоматические запросы</b>\n\n"
                f"Не удалось прочитать страницу. Как продолжим?",
                parse_mode="HTML",
                reply_markup=_blocked_url_kb(),
            )
            return

    thinking = await message.answer("💭 Думаю...")
    try:
        answer = await teacher_chat(history + [{"role": "user", "content": api_content}])
    except Exception as e:
        await thinking.delete()
        await message.answer(f"❌ Ошибка: {e}")
        return

    await thinking.delete()
    history.append({"role": "user", "content": text})
    history.append({"role": "assistant", "content": answer})
    await state.update_data(t_history=history[-30:])
    await _send_long(message, answer, parse_mode="HTML", reply_markup=_teacher_kb())
