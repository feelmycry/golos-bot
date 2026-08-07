from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from api.game_data import SALES_SCENARIOS
from services.db import (
    game_get_completed_scenarios,
    game_save_scenario_result,
    game_grant_achievement,
    game_update_player,
)

router = APIRouter()

SCENARIO_ACHIEVEMENTS = {
    1:  ("scenario_1",   {"coins": 200, "xp": 100}),
    15: ("scenario_all", {"coins": 2000, "xp": 1000}),
}


@router.get("/api/scenarios")
async def list_scenarios(request: Request, user_id: int = Depends(get_current_user)):
    done = await game_get_completed_scenarios(user_id)
    result = []
    for s in SALES_SCENARIOS:
        result.append({
            "id": s["id"],
            "title": s["title"],
            "product": s["product"],
            "client": s["client"],
            "objection": s["objection"],
            "options": s["options"],
            "xp": s["xp"],
            "coins": s["coins"],
            "completed": s["id"] in done,
        })
    return result


class ScenarioAnswerRequest(BaseModel):
    answer_idx: int


@router.post("/api/scenarios/{scenario_id}/answer")
async def answer_scenario(
    scenario_id: str,
    body: ScenarioAnswerRequest,
    request: Request,
    user_id: int = Depends(get_current_user),
):
    scenario = next((s for s in SALES_SCENARIOS if s["id"] == scenario_id), None)
    if not scenario:
        raise HTTPException(404, "Scenario not found")

    done = await game_get_completed_scenarios(user_id)
    already_done = scenario_id in done

    is_correct = body.answer_idx == scenario["correct"]
    xp_earned = 0
    coins_earned = 0
    new_achievements = []

    if is_correct and not already_done:
        xp_earned = scenario["xp"]
        coins_earned = scenario["coins"]
        await game_save_scenario_result(user_id, scenario_id, coins_earned, xp_earned)

        done_now = await game_get_completed_scenarios(user_id)
        count = len(done_now)
        for target, (ach_id, ach_reward) in SCENARIO_ACHIEVEMENTS.items():
            if count >= target:
                is_new = await game_grant_achievement(user_id, ach_id)
                if is_new:
                    await game_update_player(user_id, xp=ach_reward["xp"], coins=ach_reward["coins"])
                    new_achievements.append({"id": ach_id})

    return {
        "correct": is_correct,
        "explanation": scenario["explanation"],
        "xp_earned": xp_earned,
        "coins_earned": coins_earned,
        "already_done": already_done,
        "new_achievements": new_achievements,
    }
