from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from services.db import (
    game_get_or_create_player, game_add_shop_item,
    game_spend_coins, game_add_energy, game_get_energy,
)

router = APIRouter()

SHOP_ITEMS = [
    {"id": "hint",          "name": "💡 Подсказка",  "desc": "Раскрыть подсказку в квесте",    "cost": 300},
    {"id": "xp_boost",      "name": "⚡ XP Буст",    "desc": "+50% XP за следующий квест",      "cost": 500},
    {"id": "energy_refill", "name": "🔋 Энергия +5", "desc": "+5 попыток для квестов прямо сейчас", "cost": 200},
]


@router.get("/api/shop")
async def get_shop(request: Request, user_id: int = Depends(get_current_user)):
    player = await game_get_or_create_player(user_id)
    energy = await game_get_energy(user_id)
    return {
        "coins": player["coins"],
        "hint_charges": player.get("hint_charges", 0),
        "xp_boost_charges": player.get("xp_boost_charges", 0),
        "energy": energy["energy"],
        "max_energy": energy["max_energy"],
        "next_refill_seconds": energy["next_refill_seconds"],
        "items": SHOP_ITEMS,
    }


class BuyRequest(BaseModel):
    item_id: str


@router.post("/api/shop/buy")
async def buy_item(body: BuyRequest, request: Request, user_id: int = Depends(get_current_user)):
    item = next((i for i in SHOP_ITEMS if i["id"] == body.item_id), None)
    if not item:
        raise HTTPException(400, "Unknown item")

    if body.item_id == "energy_refill":
        success = await game_spend_coins(user_id, item["cost"])
        if success:
            await game_add_energy(user_id, 5)
    else:
        success = await game_add_shop_item(user_id, body.item_id, item["cost"])

    player = await game_get_or_create_player(user_id)
    energy = await game_get_energy(user_id)
    return {
        "success": success,
        "message": "" if success else "Недостаточно ИР",
        "coins": player["coins"],
        "hint_charges": player.get("hint_charges", 0),
        "xp_boost_charges": player.get("xp_boost_charges", 0),
        "energy": energy["energy"],
        "max_energy": energy["max_energy"],
    }
