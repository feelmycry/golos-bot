"""Сбой связи с Telegram не должен прерывать диалог (28.12.2026: у пользователя слетал разговор)."""
import pytest
from aiogram import Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import EditMessageText, GetChatMember, GetMe, SendMessage
from aiogram.types import ChatMemberLeft, ChatMemberMember, User
from aiohttp import ClientConnectorError, ServerDisconnectedError
from aiohttp.client_reqrep import ConnectionKey

from middlewares.retry import ConnectRetryMiddleware
from middlewares.subscription import SubscriptionMiddleware
from states.reverse import Reverse
from tests.test_bot_sections import Chatter, FakeSession, ai, buttons, texts  # noqa: F401

from aiogram import Router
from handlers import reverse, start


class Session(FakeSession):
    """status: 'member' | 'left' | исключение"""
    status = "member"
    checks = 0

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, GetChatMember):
            self.checks += 1
            if isinstance(self.status, type):
                raise self.status(method=method, message="Connection reset by peer")
            user = User(id=method.user_id, is_bot=False, first_name="Т")
            return (ChatMemberMember if self.status == "member" else ChatMemberLeft)(user=user)
        return await super().make_request(bot, method, timeout)


@pytest.fixture(scope="module")
def routers():
    # Роутер можно подключить только к одному диспетчеру — возвращаем прежнего родителя после тестов
    old = [(r, r._parent_router) for r in (start.router, reverse.router)]
    for r, _ in old:
        r._parent_router = None
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_routers(start.router, reverse.router)
    yield dp
    for r, parent in old:
        r._parent_router = parent


@pytest.fixture
def chat(routers):
    def make(uid):
        for observer in (routers.message, routers.callback_query):
            observer.middleware._middlewares.clear()
        gate = SubscriptionMiddleware()
        # В bot.py это inner-middleware диспетчера: наследуется всеми роутерами
        routers.message.middleware(gate)
        routers.callback_query.middleware(gate)
        c = Chatter(routers, uid)
        c.session = c.bot.session = Session()
        return c, gate
    return make


async def _talk(c):
    await c.state.set_state(Reverse.in_dialog)
    await c.state.update_data(rev_product="opif", rev_messages=[], rev_session=None)
    await c.say("Хочу на денежный рынок")
    assert len((await c.state.get_data())["rev_messages"]) == 2


@pytest.mark.asyncio
async def test_network_failure_does_not_ask_to_subscribe(chat, ai):  # noqa: F811
    c, gate = chat(7001)
    c.session.status = TelegramNetworkError
    await _talk(c)
    sent = await c.say("10 миллионов")
    assert "подписаться" not in texts(sent)
    assert len((await c.state.get_data())["rev_messages"]) == 4


@pytest.mark.asyncio
async def test_unsubscribed_user_keeps_dialog(chat, ai):  # noqa: F811
    c, gate = chat(7002)
    await _talk(c)
    before = (await c.state.get_data())["rev_messages"]
    gate._confirmed.clear()
    c.session.status = "left"
    sent = await c.press("rev:why")
    assert "подписаться" in texts(sent)
    assert not any(isinstance(m, EditMessageText) for m in sent)  # реплика диалога не стёрта

    c.session.status = "member"
    assert "Диалог сохранён" in texts(await c.press("check_sub"))
    assert await c.state.get_state() == Reverse.in_dialog.state
    await c.say("10 миллионов")
    assert (await c.state.get_data())["rev_messages"][:2] == before


@pytest.mark.asyncio
async def test_gate_still_works_and_membership_is_cached(chat, ai):  # noqa: F811
    c, gate = chat(7003)
    for status in ("left", TelegramBadRequest):
        c.session.status = status
        assert "check_sub" in {b.callback_data for b in buttons(await c.say("/start"))}
    c.session.status = "member"
    c.session.checks = 0
    await _talk(c)
    await c.say("ещё")
    assert c.session.checks == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("cause,attempts", [("connect", 3), ("dropped", 1)])
async def test_retry_only_when_request_was_not_sent(cause, attempts):
    calls = 0

    async def request(bot, method):
        nonlocal calls
        calls += 1
        try:
            if cause == "dropped":
                raise ServerDisconnectedError()
            raise ClientConnectorError(ConnectionKey("api.telegram.org", 443, True, True, None, None, None), OSError(104, "reset"))
        except Exception as e:
            raise TelegramNetworkError(method=method, message=str(e))

    with pytest.raises(TelegramNetworkError):
        await ConnectRetryMiddleware(delays=(0, 0))(request, None, SendMessage(chat_id=1, text="x"))
    assert calls == attempts
