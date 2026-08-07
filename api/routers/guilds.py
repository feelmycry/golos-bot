from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from services.db import (
    game_create_guild,
    game_join_guild,
    game_leave_guild,
    game_get_my_guild,
    game_get_guild_members,
    game_get_guild_leaderboard,
)

router = APIRouter()

GUILD_EMOJIS = ["🏰", "🦁", "🐉", "⚔️", "🛡️", "🌟", "🔥", "💎", "🦅", "🌊"]


@router.get("/api/guilds")
async def list_guilds(request: Request, user_id: int = Depends(get_current_user)):
    guilds = await game_get_guild_leaderboard()
    my_guild = await game_get_my_guild(user_id)
    my_guild_id = my_guild["id"] if my_guild else None
    for g in guilds:
        g["is_mine"] = g["id"] == my_guild_id
    return {"guilds": guilds, "my_guild": my_guild, "emojis": GUILD_EMOJIS}


@router.get("/api/guilds/my")
async def get_my_guild(request: Request, user_id: int = Depends(get_current_user)):
    guild = await game_get_my_guild(user_id)
    if not guild:
        return {"guild": None, "members": []}
    members = await game_get_guild_members(guild["id"])
    return {"guild": guild, "members": members}


class CreateGuildRequest(BaseModel):
    name: str
    emoji: str = "🏰"


@router.post("/api/guilds")
async def create_guild(body: CreateGuildRequest, request: Request, user_id: int = Depends(get_current_user)):
    name = body.name.strip()
    if not name or len(name) > 30:
        raise HTTPException(400, "Название гильдии: 1–30 символов")
    if body.emoji not in GUILD_EMOJIS:
        raise HTTPException(400, "Недопустимый эмодзи")
    existing = await game_get_my_guild(user_id)
    if existing:
        raise HTTPException(400, "Вы уже состоите в гильдии")
    try:
        guild_id = await game_create_guild(user_id, name, body.emoji)
    except Exception:
        raise HTTPException(400, "Название занято")
    guild = await game_get_my_guild(user_id)
    return {"success": True, "guild_id": guild_id, "guild": guild}


class JoinGuildRequest(BaseModel):
    guild_id: int


@router.post("/api/guilds/join")
async def join_guild(body: JoinGuildRequest, request: Request, user_id: int = Depends(get_current_user)):
    existing = await game_get_my_guild(user_id)
    if existing:
        raise HTTPException(400, "Сначала покиньте текущую гильдию")
    ok = await game_join_guild(user_id, body.guild_id)
    if not ok:
        raise HTTPException(404, "Гильдия не найдена")
    guild = await game_get_my_guild(user_id)
    return {"success": True, "guild": guild}


@router.post("/api/guilds/leave")
async def leave_guild(request: Request, user_id: int = Depends(get_current_user)):
    await game_leave_guild(user_id)
    return {"success": True}
