import logging
import os
from fastapi import HTTPException, Request
from config import TELEGRAM_TOKEN, ADMIN_IDS
from api.auth import validate_init_data
from services.db import is_user_blocked

log = logging.getLogger(__name__)
DEV_USER_ID = int(os.getenv("DEV_USER_ID", "0"))


async def get_current_user(request: Request) -> int:
    if DEV_USER_ID:
        return DEV_USER_ID
    user_id = _authenticate(request)
    if user_id not in ADMIN_IDS and await is_user_blocked(user_id):
        raise HTTPException(status_code=403, detail="Доступ заблокирован")
    return user_id


def _authenticate(request: Request) -> int:
    # HMAC token from ?t= query param (Telegram Desktop fallback)
    token = request.query_params.get("t", "")
    if token:
        from services.miniapp_auth import validate_token
        uid = validate_token(token)
        if uid:
            log.info("Auth via token for user %d", uid)
            return uid

    init_data = request.headers.get("X-Telegram-Init-Data", "")
    if init_data:
        try:
            user_data = validate_init_data(init_data, TELEGRAM_TOKEN)
            return int(user_data["id"])
        except (ValueError, KeyError) as e:
            log.warning("initData validation failed: %s", e)

    raise HTTPException(status_code=401, detail="Сессия истекла. Закройте игру и откройте её заново из бота.")
