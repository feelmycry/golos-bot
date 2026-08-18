from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from api.game_data import STOCK_CONFIG
from services.db import (
    game_auction_list,
    game_auction_buy,
    game_auction_cancel,
    game_auction_get_listings,
    game_add_activity,
    get_user_first_name,
)

router = APIRouter()


@router.get("/api/auction")
async def get_listings(request: Request, user_id: int = Depends(get_current_user),
                       stock_id: str | None = None):
    listings = await game_auction_get_listings(stock_id=stock_id)
    return {"listings": listings}


@router.get("/api/auction/my")
async def get_my_listings(request: Request, user_id: int = Depends(get_current_user)):
    listings = await game_auction_get_listings(seller_id=user_id)
    return {"listings": listings}


class ListRequest(BaseModel):
    stock_id: str
    qty: int
    price_each: int


@router.post("/api/auction")
async def create_listing(body: ListRequest, request: Request, user_id: int = Depends(get_current_user)):
    if body.qty < 1:
        raise HTTPException(400, "qty must be >= 1")
    if body.price_each < 1:
        raise HTTPException(400, "price_each must be >= 1")
    if body.stock_id not in STOCK_CONFIG:
        raise HTTPException(404, "Акция не найдена")
    first_name = await get_user_first_name(user_id)
    listing = await game_auction_list(user_id, first_name, body.stock_id, body.qty, body.price_each)
    if not listing:
        raise HTTPException(400, "Недостаточно акций")
    cfg = STOCK_CONFIG[body.stock_id]
    await game_add_activity(
        user_id, first_name, "auction",
        f"{first_name} выставил {body.qty} акций {cfg['ticker']} по {body.price_each} ИР на аукцион",
        "🏦",
    )
    return {"success": True, "listing": listing}


@router.post("/api/auction/{listing_id}/buy")
async def buy_listing(listing_id: int, request: Request, user_id: int = Depends(get_current_user)):
    first_name = await get_user_first_name(user_id)
    result = await game_auction_buy(listing_id, user_id, first_name)
    if not result["success"]:
        reasons = {
            "not_found": "Лот не найден или уже продан",
            "own_listing": "Нельзя купить собственный лот",
            "insufficient_coins": "Недостаточно ИР",
        }
        raise HTTPException(400, reasons.get(result.get("reason", ""), "Ошибка"))
    await game_add_activity(
        user_id, first_name, "auction",
        f"{first_name} купил {result['qty']} акций на аукционе за {result['total_cost']} ИР",
        "🤝",
    )
    return result


@router.delete("/api/auction/{listing_id}")
async def cancel_listing(listing_id: int, request: Request, user_id: int = Depends(get_current_user)):
    ok = await game_auction_cancel(listing_id, user_id)
    if not ok:
        raise HTTPException(404, "Лот не найден или уже завершён")
    return {"success": True}
