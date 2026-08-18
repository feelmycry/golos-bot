from fastapi import APIRouter, Depends, Request

from api.deps import get_current_user
from api.game_data import STOCK_CONFIG, get_stock_info, _get_today_events, _get_market_window
from services.db import (
    game_get_location_progress,
    game_get_activity_feed,
    game_get_shareholders,
    game_get_majority_holder,
    game_get_pressure_modifier,
)

router = APIRouter()


@router.get("/api/market/window")
async def get_window(request: Request, user_id: int = Depends(get_current_user)):
    return _get_market_window() or {}


@router.get("/api/market/events")
async def get_market_events(request: Request, user_id: int = Depends(get_current_user)):
    return _get_today_events()


@router.get("/api/market/portfolio")
async def get_portfolio(request: Request, user_id: int = Depends(get_current_user)):
    loc_progress = await game_get_location_progress(user_id)
    holdings = []
    total_value = 0
    for loc_id, cfg in STOCK_CONFIG.items():
        p = loc_progress.get(loc_id, {})
        shares = p.get("shares", 0)
        if shares > 0:
            price, change = get_stock_info(loc_id)
            value = price * shares
            total_value += value
            holdings.append({
                "id": loc_id,
                "ticker": cfg["ticker"],
                "name": cfg["name"],
                "shares": shares,
                "price": price,
                "change_pct": round(change, 2),
                "value": value,
            })
    holdings.sort(key=lambda x: x["value"], reverse=True)
    return {"holdings": holdings, "total_value": total_value}


@router.get("/api/market/feed")
async def get_feed(request: Request, user_id: int = Depends(get_current_user)):
    return await game_get_activity_feed(30)


@router.get("/api/market/shareholders")
async def get_all_shareholders(request: Request, user_id: int = Depends(get_current_user)):
    result = {}
    for loc_id, cfg in STOCK_CONFIG.items():
        shareholders = await game_get_shareholders(loc_id)
        majority = shareholders[0]["user_id"] if shareholders else None
        modifier = await game_get_pressure_modifier(loc_id)
        result[loc_id] = {
            "name": cfg["name"],
            "ticker": cfg["ticker"],
            "shareholders": shareholders,
            "majority_holder": majority,
            "pressure_modifier": round((modifier - 1.0) * 100, 1),
        }
    return result
