import io
import re

import aiohttp
from bs4 import BeautifulSoup
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from states.teacher import Teacher
from services.claude import teacher_chat, teacher_chat_with_pdf
from services.whisper import transcribe_voice

router = Router()

_URL_RE = re.compile(r'https?://[^\s<>"\']+')
_SUPPORTED_EXTS = {'pdf', 'docx', 'doc', 'xlsx', 'xls', 'pptx'}


def _teacher_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🗑 Очистить историю", callback_data="teacher:clear")
    b.button(text="🏠 Главное меню", callback_data="back_to_menu")
    b.adjust(2)
    return b.as_markup()


async def _send_long(message: Message, text: str, **kwargs):
    """Split and send text that may exceed Telegram's 4096 char limit."""
    limit = 4000
    while text:
        if len(text) <= limit:
            await message.answer(text, **kwargs)
            return
        split = text.rfind('\n', 0, limit)
        if split < 100:
            split = limit
        await message.answer(text[:split], parse_mode=kwargs.get('parse_mode'))
        text = text[split:].lstrip('\n')


async def _fetch_url_text(url: str) -> str | None:
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=timeout) as resp:
                if resp.status != 200:
                    return None
                html = await resp.text(errors='replace')
        soup = BeautifulSoup(html, 'html.parser')
        for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'aside', 'ads']):
            tag.decompose()
        text = soup.get_text(separator='\n', strip=True)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text[:15000]
    except Exception:
        return None


def _extract_docx(file_bytes: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(file_bytes))
    parts = []
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text)
    # Also extract tables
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
    await state.update_data(bank=bank, segment=segment, t_history=[])
    await callback.message.edit_text(
        "🗑 <b>История диалога очищена</b>\n\nЗадайте новый вопрос:",
        parse_mode="HTML",
        reply_markup=_teacher_kb(),
    )
    await callback.answer("История очищена")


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
        await message.answer("❌ Не удалось распознать речь. Попробуйте ещё раз или напишите текстом.")
        return
    await message.answer(f"🎙 <i>Распознано:</i> {text}", parse_mode="HTML")
    await _process_text_question(message, state, text)


@router.message(Teacher.in_chat, F.document)
async def teacher_document(message: Message, state: FSMContext, bot: Bot):
    doc = message.document
    fname = doc.file_name or "document"
    ext = fname.rsplit('.', 1)[-1].lower() if '.' in fname else ''
    question = (message.caption or "").strip() or "Проанализируй этот документ подробно. Дай детальный разбор содержимого, ключевые выводы и практические рекомендации."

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
                f"Содержимое:\n{extracted[:20000]}\n\n"
                f"Запрос: {question}"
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
                f"Данные из таблицы:\n{extracted[:20000]}\n\n"
                f"Запрос: {question}"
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
                f"Содержимое слайдов:\n{extracted[:20000]}\n\n"
                f"Запрос: {question}"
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
            f"❌ Библиотека <code>{missing}</code> не установлена на сервере. "
            f"Обратитесь к администратору.",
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

    await _send_long(message, answer, parse_mode="HTML", reply_markup=_teacher_kb())


@router.message(Teacher.in_chat, F.text)
async def teacher_text(message: Message, state: FSMContext):
    await _process_text_question(message, state, message.text.strip())


async def _process_text_question(message: Message, state: FSMContext, text: str):
    data = await state.get_data()
    history: list = list(data.get("t_history", []))

    urls = _URL_RE.findall(text)
    api_content = text

    if urls:
        status = await message.answer("🔗 Читаю страницу по ссылке...")
        url_texts = []
        for url in urls[:2]:
            page_text = await _fetch_url_text(url)
            if page_text:
                url_texts.append(f"Содержимое страницы {url}:\n{page_text}")
            else:
                await message.answer(f"⚠️ Не удалось прочитать: {url}")
        await status.delete()
        if url_texts:
            api_content = (
                f"Пользователь прислал ссылку и задал вопрос.\n\n"
                + "\n\n".join(url_texts)
                + f"\n\nЗапрос пользователя: {text}"
            )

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
