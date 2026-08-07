import hashlib
import json
import random
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from api.game_data import LOCATIONS, WORLD_LOCATIONS
from services.db import (
    game_get_or_create_player,
    game_flash_today_done,
    game_save_flash_result,
    game_create_duel,
    game_get_duel,
    game_join_duel,
    game_save_duel_result,
    game_get_open_duels,
    game_update_player,
    game_add_weekly_xp,
)
from datetime import timedelta

router = APIRouter()

_FLASH_XP_PER_CORRECT = 60
_FLASH_COINS_PER_CORRECT = 40
_DUEL_WIN_XP = 300
_DUEL_WIN_COINS = 200
_DUEL_LOSE_XP = 50
_DUEL_LOSE_COINS = 30


def _all_quests() -> list[dict]:
    quests = []
    for loc in {**LOCATIONS, **WORLD_LOCATIONS}.values():
        for q in loc.get("quests", []):
            quests.append(q)
    return quests


def _week_start() -> str:
    today = date.today()
    return (today - timedelta(days=today.weekday())).isoformat()


def _flash_questions(user_id: int) -> list[dict]:
    seed_str = f"flash:{date.today().isoformat()}:{user_id}"
    h = int(hashlib.sha256(seed_str.encode()).hexdigest()[:8], 16)
    rng = random.Random(h)
    pool = _all_quests()
    selected = rng.sample(pool, min(5, len(pool)))
    return [
        {
            "id": q["id"],
            "title": q["title"],
            "question": q["question"],
            "options": q["options"],
        }
        for q in selected
    ]


def _flash_correct_map(user_id: int) -> dict[str, int]:
    seed_str = f"flash:{date.today().isoformat()}:{user_id}"
    h = int(hashlib.sha256(seed_str.encode()).hexdigest()[:8], 16)
    rng = random.Random(h)
    pool = _all_quests()
    selected = rng.sample(pool, min(5, len(pool)))
    return {q["id"]: q["correct"] for q in selected}


def _duel_questions() -> list[dict]:
    seed_str = f"duel:{date.today().isoformat()}:{random.randint(0, 999999)}"
    rng = random.Random(seed_str)
    pool = _all_quests()
    selected = rng.sample(pool, min(5, len(pool)))
    return selected


@router.get("/api/duel/flash")
async def get_flash(request: Request, user_id: int = Depends(get_current_user)):
    done = await game_flash_today_done(user_id)
    questions = _flash_questions(user_id)
    return {
        "done": done,
        "questions": questions,
        "xp_per_correct": _FLASH_XP_PER_CORRECT,
        "coins_per_correct": _FLASH_COINS_PER_CORRECT,
    }


class FlashSubmitRequest(BaseModel):
    answers: list[int]


@router.post("/api/duel/flash/submit")
async def submit_flash(body: FlashSubmitRequest, request: Request, user_id: int = Depends(get_current_user)):
    if await game_flash_today_done(user_id):
        raise HTTPException(400, "Флэш-квиз уже пройден сегодня")
    correct_map = _flash_correct_map(user_id)
    questions = _flash_questions(user_id)
    if len(body.answers) != len(questions):
        raise HTTPException(400, "Неверное количество ответов")

    score = 0
    results = []
    for i, q in enumerate(questions):
        user_ans = body.answers[i]
        correct = correct_map[q["id"]]
        is_correct = user_ans == correct
        if is_correct:
            score += 1
        results.append({"id": q["id"], "correct": is_correct, "correct_idx": correct})

    xp = score * _FLASH_XP_PER_CORRECT
    coins = score * _FLASH_COINS_PER_CORRECT
    await game_save_flash_result(user_id, score, xp, coins)
    week = _week_start()
    if xp > 0:
        await game_add_weekly_xp(user_id, week, xp)

    return {"score": score, "total": len(questions), "xp_earned": xp, "coins_earned": coins, "results": results}


@router.get("/api/duel/open")
async def get_open_duels(request: Request, user_id: int = Depends(get_current_user)):
    duels = await game_get_open_duels(user_id)
    return duels


@router.post("/api/duel/create")
async def create_duel(request: Request, user_id: int = Depends(get_current_user)):
    questions = _duel_questions()
    questions_json = json.dumps(
        [{"id": q["id"], "title": q["title"], "question": q["question"],
          "options": q["options"], "correct": q["correct"]} for q in questions],
        ensure_ascii=False,
    )
    duel_id = await game_create_duel(user_id, questions_json)
    return {"duel_id": duel_id}


@router.post("/api/duel/{duel_id}/join")
async def join_duel(duel_id: int, request: Request, user_id: int = Depends(get_current_user)):
    ok = await game_join_duel(duel_id, user_id)
    if not ok:
        raise HTTPException(400, "Не удалось присоединиться к дуэли")
    duel = await game_get_duel(duel_id)
    questions = json.loads(duel["questions_json"])
    return {
        "duel_id": duel_id,
        "questions": [{"id": q["id"], "title": q["title"], "question": q["question"], "options": q["options"]} for q in questions],
    }


@router.get("/api/duel/{duel_id}")
async def get_duel(duel_id: int, request: Request, user_id: int = Depends(get_current_user)):
    duel = await game_get_duel(duel_id)
    if not duel:
        raise HTTPException(404, "Дуэль не найдена")
    questions = json.loads(duel["questions_json"])
    is_challenger = duel["challenger_id"] == user_id
    my_score = duel["challenger_score"] if is_challenger else duel["opponent_score"]
    opp_score = duel["opponent_score"] if is_challenger else duel["challenger_score"]
    return {
        "id": duel_id,
        "status": duel["status"],
        "is_challenger": is_challenger,
        "my_score": my_score,
        "opponent_score": opp_score,
        "questions": [{"id": q["id"], "title": q["title"], "question": q["question"], "options": q["options"]} for q in questions],
    }


class DuelSubmitRequest(BaseModel):
    answers: list[int]


@router.post("/api/duel/{duel_id}/submit")
async def submit_duel(duel_id: int, body: DuelSubmitRequest, request: Request, user_id: int = Depends(get_current_user)):
    duel = await game_get_duel(duel_id)
    if not duel:
        raise HTTPException(404, "Дуэль не найдена")
    if duel["status"] == "pending":
        raise HTTPException(400, "Дуэль ещё не начата")
    if duel["status"] == "completed":
        raise HTTPException(400, "Дуэль завершена")

    is_challenger = duel["challenger_id"] == user_id
    my_current = duel["challenger_score"] if is_challenger else duel["opponent_score"]
    if my_current >= 0:
        raise HTTPException(400, "Вы уже ответили")

    questions = json.loads(duel["questions_json"])
    if len(body.answers) != len(questions):
        raise HTTPException(400, "Неверное количество ответов")

    score = sum(1 for i, q in enumerate(questions) if body.answers[i] == q["correct"])
    result = await game_save_duel_result(duel_id, user_id, score)
    duel_state = result["duel"]
    both_done = result["challenger_done"] and result["opponent_done"]

    xp_earned = 0
    coins_earned = 0
    outcome = None

    if both_done:
        c_score = duel_state["challenger_score"]
        o_score = duel_state["opponent_score"]
        if c_score == o_score:
            outcome = "draw"
            xp_earned = _DUEL_LOSE_XP
            coins_earned = _DUEL_LOSE_COINS
            await game_update_player(user_id, xp=xp_earned, coins=coins_earned)
        elif (is_challenger and c_score > o_score) or (not is_challenger and o_score > c_score):
            outcome = "win"
            xp_earned = _DUEL_WIN_XP
            coins_earned = _DUEL_WIN_COINS
            await game_update_player(user_id, xp=xp_earned, coins=coins_earned)
        else:
            outcome = "lose"
            xp_earned = _DUEL_LOSE_XP
            coins_earned = _DUEL_LOSE_COINS
            await game_update_player(user_id, xp=xp_earned, coins=coins_earned)
        if xp_earned > 0:
            await game_add_weekly_xp(user_id, _week_start(), xp_earned)

    return {
        "score": score,
        "both_done": both_done,
        "outcome": outcome,
        "xp_earned": xp_earned,
        "coins_earned": coins_earned,
    }
