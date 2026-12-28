"""Сквозные тесты разделов бота: апдейты идут через настоящие роутеры, Telegram и AI подменены."""
import hashlib
import hmac
import itertools
import json
import time
from datetime import datetime
from urllib.parse import urlencode

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import AnswerCallbackQuery, DeleteMessage, GetMe
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from handlers import dialog, game_app, products, reverse, setup, start
from handlers.products import card_text
from prompts.templates import PRODUCT_INFO
from services import claude, db
from services import product_catalog as catalog

ADMIN = 1
_ids = itertools.count(1000)


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent = []

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        if isinstance(method, (AnswerCallbackQuery, DeleteMessage)):
            return True
        if isinstance(method, GetMe):
            return User(id=123456, is_bot=True, first_name="bot", username="bot")
        return Message(message_id=next(_ids), date=datetime.now(),
                       chat=Chat(id=method.chat_id, type="private"),
                       text=getattr(method, "text", "")).as_(bot)

    async def stream_content(self, *a, **k):
        yield b""

    async def close(self):
        pass


@pytest.fixture(scope="module")
def dispatcher():
    dp = Dispatcher(storage=MemoryStorage())
    for m in (start, setup, dialog, reverse, products, game_app):
        dp.include_router(m.router)
    return dp


class Chatter:
    def __init__(self, dp, uid):
        self.dp, self.uid = dp, uid
        self.session = FakeSession()
        self.bot = Bot("123456:TEST", session=self.session)
        self.user = User(id=uid, is_bot=False, first_name="Тест")

    def _msg(self, text, sender):
        return Message(message_id=next(_ids), date=datetime.now(),
                       chat=Chat(id=self.uid, type="private"), from_user=sender, text=text)

    async def _feed(self, **kw):
        self.session.sent.clear()
        await self.dp.feed_update(self.bot, Update(update_id=next(_ids), **kw))
        return self.session.sent

    async def say(self, text):
        return await self._feed(message=self._msg(text, self.user))

    async def press(self, data):
        return await self._feed(callback_query=CallbackQuery(
            id="1", from_user=self.user, chat_instance="1", data=data, message=self._msg("x", self.user)))

    @property
    def state(self):
        return self.dp.fsm.get_context(self.bot, self.uid, self.uid)


def texts(sent):
    return "\n".join(t for m in sent if (t := getattr(m, "text", None)))


def buttons(sent):
    return [b for m in sent if getattr(getattr(m, "reply_markup", None), "inline_keyboard", None)
            for row in m.reply_markup.inline_keyboard for b in row]


@pytest.fixture
def ai(monkeypatch):
    calls = []

    async def reply(messages, product):
        calls.append(list(messages))
        return "Ответ <сотрудника> & Ко"

    async def text(*a):
        return "<b>Разбор</b>"
    monkeypatch.setattr(claude, "employee_reply", reply)
    monkeypatch.setattr(claude, "explain_employee_reply", text)
    monkeypatch.setattr(claude, "reverse_summary", text)
    monkeypatch.setattr(claude, "product_answer", text)
    return calls


# ── Каталог ──

def test_catalog_matches_training_products():
    ids = {pid for b in ("alpha", "vtb", "gpb") for s in ("mass", "premium") for pid, _ in catalog.bank_products(b, s)}
    assert ids == set(PRODUCT_INFO)


@pytest.mark.parametrize("pid", list(PRODUCT_INFO))
def test_cards_fit_telegram(pid):
    for page in range(5):
        text = card_text(pid, page)
        assert len(text) < 4096
        for tag in ("b", "i"):
            assert text.count(f"<{tag}>") == text.count(f"</{tag}>")
    questions = catalog.quiz(pid)
    assert len(questions) == 5
    for q in questions:
        assert len(set(q["options"])) == 3
    assert len(f"prod:a:{pid}:4:2:5".encode()) <= 64
    assert catalog.quiz(pid) == questions  # порядок ответов стабилен


# ── Я — клиент ──

@pytest.mark.asyncio
async def test_reverse_dialog_full_flow(dispatcher, ai):
    u = Chatter(dispatcher, ADMIN)
    await u.state.update_data(bank="vtb", segment="premium")
    assert any(b.callback_data == "rev:p:vtbpp_sov" for b in buttons(await u.press("rev:menu")))
    await u.press("rev:p:vtbpp_sov")
    assert "Ответ &lt;сотрудника&gt; &amp; Ко" in texts(await u.say("Здравствуйте"))
    assert ai[-1] == [{"role": "client", "content": "Здравствуйте"}]
    await u.press("rev:o:0")
    assert [m["role"] for m in ai[-1]] == ["client", "employee", "client"]
    assert "Разбор" in texts(await u.press("rev:why"))
    done = await u.press("rev:end")
    assert "prod:train:vtbpp_sov" in [b.callback_data for b in buttons(done)]
    assert await u.state.get_state() is None
    assert (await u.state.get_data())["bank"] == "vtb"  # банк не теряется
    assert (await db.get_user_stats(ADMIN))["total"] == 0  # статистика тренировок не задета
    assert (await db.get_user_sessions(ADMIN))[0]["is_complete"] == 1
    # переход «теперь попробую сам»
    assert any(b.callback_data == "cohort:young" for b in buttons(await u.press("prod:train:vtbpp_sov")))
    assert (await u.state.get_data())["product"] == "vtbpp_sov"


@pytest.mark.asyncio
async def test_reverse_uses_shared_free_limit(dispatcher, ai):
    u = Chatter(dispatcher, 501)
    await u.press("rev:p:pds")
    assert "Пробная" not in texts(await u.say("раз"))
    assert "Пробная" in texts(await u.say("два"))
    assert "Пробная" in texts(await u.press("rev:p:pds"))
    assert len(ai) == 2


@pytest.mark.asyncio
async def test_reverse_ai_failure_keeps_dialog(dispatcher, ai, monkeypatch):
    async def boom(*a):
        raise RuntimeError
    monkeypatch.setattr(claude, "employee_reply", boom)
    u = Chatter(dispatcher, 502)
    await u.press("rev:p:pds")
    assert "ещё раз" in texts(await u.say("привет"))
    assert (await u.state.get_data())["rev_messages"] == []
    assert await db.get_free_messages_used(502) == 0


# ── Продукты ──

@pytest.mark.asyncio
async def test_product_quiz_marks_passed(dispatcher):
    u = Chatter(dispatcher, 503)
    await u.press("prod:p:oms:4")
    await u.press("prod:quiz:oms")
    score = 0
    for i, q in enumerate(catalog.quiz("oms")):
        sent = await u.press(f"prod:a:oms:{i}:{q['correct']}:{score}")
        score += 1
        assert "Верно!" in texts(sent)
        sent = await u.press(buttons(sent)[0].callback_data)
    assert "5 из 5" in texts(sent)
    assert await db.get_passed_products(503) == {"oms"}
    await u.press("prod:r:oms:1")  # неудачный повтор не снимает отметку
    assert await db.get_passed_products(503) == {"oms"}
    assert any(b.text.startswith("✅") for b in buttons(await u.press("prod:menu")))


@pytest.mark.asyncio
async def test_product_questions_daily_limit(dispatcher, ai):
    u = Chatter(dispatcher, 504)
    await u.press("prod:ask:pds")
    for _ in range(products.DAILY_QUESTIONS):
        assert "Разбор" in texts(await u.say("вопрос"))
    assert "лимит" in texts(await u.say("ещё вопрос"))


# ── Меню и игра ──

def test_menu_is_short_and_rest_is_under_one_button():
    def cbs(kb):
        return {b.callback_data for row in kb.inline_keyboard for b in row}
    reply = {b.text for row in start._reply_kb().keyboard for b in row}
    assert reply <= start._REPLY_TEXTS and len(reply) == 5
    moved = {"prod:menu", "learning:menu", "teacher:start", "lit:menu", "support:menu", "pay:menu"}
    assert "more:menu" in cbs(start._main_kb(600))
    assert not moved & cbs(start._main_kb(600))
    assert moved <= cbs(start._more_kb(600))
    assert not {"kb:menu", "kids:menu"} & cbs(start._more_kb(600))
    assert {"kb:menu", "kids:menu"} <= cbs(start._more_kb(ADMIN))


@pytest.mark.asyncio
async def test_more_menu_opens_from_both_keyboards(dispatcher):
    u = Chatter(dispatcher, 507)
    for sent in (await u.say(start.MORE_TEXT), await u.press("more:menu")):
        assert {"prod:menu", "pay:menu"} <= {b.callback_data for b in buttons(sent)}


@pytest.mark.asyncio
async def test_game_opens_miniapp_for_everyone(dispatcher):
    u = Chatter(dispatcher, 505)
    for sent in (await u.say("🎮 Игра"), await u.press("game:open"), await u.press("game:guild_join:3"),
                 await u.say("/start duel_5")):
        assert any(b.web_app and b.web_app.url.startswith("https://game.example?t=505.") for b in buttons(sent))
    assert "недоступен" in texts(await u.say("👶 Для детей"))
    assert "Я — клиент" in texts(await u.say("🔄 Я — клиент"))
    assert "Изучено" in texts(await u.say("📦 Продукты"))


@pytest.mark.asyncio
async def test_help_fits_telegram(dispatcher):
    assert len(texts(await Chatter(dispatcher, 506).press("help:guide"))) < 4096


# ── API мини-аппа ──

@pytest.mark.asyncio
async def test_energy_and_income_routes(client):
    assert "energy" in (await client.get("/api/map/energy")).json()
    assert (await client.get("/api/map/income")).status_code == 200


def _init_data(uid):
    params = {"auth_date": str(int(time.time())), "user": json.dumps({"id": uid})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    key = hmac.new(b"WebAppData", b"123456:TEST", hashlib.sha256).digest()
    params["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(params)


@pytest.mark.asyncio
async def test_api_auth(client, monkeypatch):
    monkeypatch.setattr("api.deps.DEV_USER_ID", 0)
    # подделанный ID администратора без подписи больше не принимается
    assert (await client.get("/api/me", headers={"X-Telegram-User-Id": "1"})).status_code == 401
    await db.upsert_user(700, "u", "Анна")
    headers = {"X-Telegram-Init-Data": _init_data(700)}
    # просроченный токен из старой кнопки не мешает входу по подписи Telegram
    me = (await client.get("/api/me?t=700.1.bad", headers=headers)).json()
    assert me["first_name"] == "Анна" and me["streak_days"] == 1
    await db.set_user_blocked(700, True)
    assert (await client.get("/api/me", headers=headers)).status_code == 403
