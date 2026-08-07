"""Re-exports game constants and helpers from handlers/game.py."""
from handlers.game import (
    LOCATIONS,
    WORLD_LOCATIONS,
    STOCK_CONFIG,
    ACHIEVEMENTS,
    DAILY_TASKS,
    FUTURE_LOCATIONS,
    MARKET_EVENTS,
    SALES_SCENARIOS,
    parse_level,
    xp_for_level,
    streak_multiplier,
    _stock_price,
    _stock_info as get_stock_info,
    _get_today_events,
)

def _get_market_window() -> dict | None:
    """Returns active market opportunity window (09-11 or 18-20 MSK), or None."""
    from datetime import datetime, timezone, timedelta, date as _date
    import hashlib
    MSK = timezone(timedelta(hours=3))
    now = datetime.now(MSK)
    hour = now.hour
    if 9 <= hour < 11:
        window_num = 1
    elif 18 <= hour < 20:
        window_num = 2
    else:
        return None
    stocks = list(STOCK_CONFIG.keys())
    seed = f"window:{_date.today().isoformat()}:{window_num}"
    h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    stock_id = stocks[h % len(stocks)]
    cfg = STOCK_CONFIG[stock_id]
    price, change = get_stock_info(stock_id)
    end_hour = 11 if window_num == 1 else 20
    end_time = now.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    remaining_seconds = max(0, int((end_time - now).total_seconds()))
    return {
        "stock_id": stock_id,
        "name": cfg["name"],
        "ticker": cfg["ticker"],
        "current_price": price,
        "change_pct": round(change, 2),
        "window_num": window_num,
        "remaining_seconds": remaining_seconds,
    }


STATUS_TITLES = {
    1:  "🌱 Стажёр",
    5:  "📊 Аналитик",
    10: "🏆 Младший аналитик",
    15: "💎 Аналитик рынка",
    20: "🦅 Легенда Мосбиржи",
}


def get_status(level: int) -> str:
    title = "🌱 Стажёр"
    for lvl, name in STATUS_TITLES.items():
        if level >= lvl:
            title = name
    return title


def all_locations() -> dict[str, dict]:
    return {**LOCATIONS, **WORLD_LOCATIONS}
