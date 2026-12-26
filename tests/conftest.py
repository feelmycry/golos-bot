import asyncio
import os
import tempfile

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

# До импорта приложения: тесты не должны трогать рабочую БД и ключи
os.environ["DEV_USER_ID"] = "99999"  # bypass auth in tests
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="golos_test_"), "test.db")
os.environ["TELEGRAM_TOKEN"] = "123456:TEST"
os.environ["ADMIN_IDS"] = "1"
os.environ["MINIAPP_URL"] = "https://game.example"
os.environ["REDIS_URL"] = ""

from api.server import app
from services.db import init_db

asyncio.run(init_db())


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
