import hashlib
import json
import random
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from api.game_data import LOCATIONS, WORLD_LOCATIONS
from services.db import (
    game_create_guild,
    game_join_guild,
    game_leave_guild,
    game_get_my_guild,
    game_get_guild_members,
    game_get_guild_leaderboard,
    game_get_guild_daily,
    game_guild_daily_user_done,
    game_submit_guild_daily,
    game_get_guild_daily_status,
    game_update_player,
    game_get_guild_war,
    game_get_raid_status,
    game_raid_attack,
    game_get_raid_hits_today,
    game_add_activity,
    get_user_first_name,
    _MAX_RAID_ATTACKS,
)

router = APIRouter()


def _guild_daily_questions(guild_id: int) -> list[dict]:
    seed = f"guild_daily:{guild_id}:{date.today().isoformat()}"
    h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    rng = random.Random(h)
    pool = [q for loc in {**LOCATIONS, **WORLD_LOCATIONS}.values() for q in loc.get("quests", [])]
    return rng.sample(pool, min(3, len(pool)))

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


@router.get("/api/guilds/daily")
async def get_guild_daily(request: Request, user_id: int = Depends(get_current_user)):
    guild = await game_get_my_guild(user_id)
    if not guild:
        raise HTTPException(400, "Вы не в гильдии")
    guild_id = guild["id"]
    questions_raw = _guild_daily_questions(guild_id)
    questions_json = json.dumps(
        [{"id": q["id"], "question": q["question"], "options": q["options"], "correct": q["correct"]} for q in questions_raw],
        ensure_ascii=False,
    )
    await game_get_guild_daily(guild_id, questions_json)
    already_done = await game_guild_daily_user_done(guild_id, user_id)
    status = await game_get_guild_daily_status(guild_id)
    return {
        "guild_id": guild_id,
        "guild_name": guild["name"],
        "guild_emoji": guild["emoji"],
        "questions": [{"id": q["id"], "question": q["question"], "options": q["options"]} for q in questions_raw],
        "already_done": already_done,
        "answered_count": status["answered_count"],
        "member_count": status["member_count"],
        "bonus_paid": status["bonus_paid"],
        "bonus_coins": 100,
    }


class GuildDailySubmitRequest(BaseModel):
    answers: list[int]


@router.post("/api/guilds/daily/submit")
async def submit_guild_daily(body: GuildDailySubmitRequest, request: Request, user_id: int = Depends(get_current_user)):
    guild = await game_get_my_guild(user_id)
    if not guild:
        raise HTTPException(400, "Вы не в гильдии")
    guild_id = guild["id"]
    questions_raw = _guild_daily_questions(guild_id)
    if len(body.answers) != len(questions_raw):
        raise HTTPException(400, "Неверное количество ответов")
    already_done = await game_guild_daily_user_done(guild_id, user_id)
    if already_done:
        raise HTTPException(400, "Вы уже ответили сегодня")
    score = sum(1 for i, q in enumerate(questions_raw) if body.answers[i] == q["correct"])
    results = [
        {"correct": body.answers[i] == questions_raw[i]["correct"], "correct_idx": questions_raw[i]["correct"]}
        for i in range(len(questions_raw))
    ]
    result = await game_submit_guild_daily(guild_id, user_id, score)
    if score > 0:
        await game_update_player(user_id, xp=score * 30, coins=score * 20)
    status = await game_get_guild_daily_status(guild_id)
    return {
        "score": score,
        "total": len(questions_raw),
        "results": results,
        "bonus_triggered": result["bonus_triggered"],
        "answered_count": status["answered_count"],
        "member_count": status["member_count"],
        "bonus_paid": status["bonus_paid"],
    }


@router.get("/api/guilds/war")
async def get_guild_war(request: Request, user_id: int = Depends(get_current_user)):
    guild = await game_get_my_guild(user_id)
    if not guild:
        raise HTTPException(400, "Вы не в гильдии")
    war = await game_get_guild_war(guild["id"])
    if not war:
        return {"war": None, "message": "Нет активной войны на этой неделе"}
    return {"war": war}


@router.get("/api/guilds/raid")
async def get_guild_raid(request: Request, user_id: int = Depends(get_current_user)):
    guild = await game_get_my_guild(user_id)
    if not guild:
        raise HTTPException(400, "Вы не в гильдии")
    raid = await game_get_raid_status(guild["id"])
    hits_today = await game_get_raid_hits_today(raid["id"], user_id)
    return {**raid, "my_hits_today": hits_today, "max_attacks": _MAX_RAID_ATTACKS}


class RaidAttackRequest(BaseModel):
    raid_id: int


@router.post("/api/guilds/raid/attack")
async def attack_raid(body: RaidAttackRequest, request: Request, user_id: int = Depends(get_current_user)):
    guild = await game_get_my_guild(user_id)
    if not guild:
        raise HTTPException(400, "Вы не в гильдии")
    from services.db import game_get_or_create_player
    player = await game_get_or_create_player(user_id)
    level = max(1, player["xp"] // 100)
    import random as _random
    damage = _random.randint(20 + level, 50 + level * 2)
    result = await game_raid_attack(body.raid_id, user_id, damage)
    if result.get("success") and result.get("boss_killed"):
        first_name = await get_user_first_name(user_id)
        from services.db import game_ensure_raid as _ger
        raid_status = await game_get_raid_status(guild["id"])
        await game_add_activity(
            user_id, first_name, "raid",
            f"Гильдия {guild['emoji']} {guild['name']} победила {raid_status['boss_emoji']} {raid_status['boss_name']}!",
            "⚔️",
        )
    return result
