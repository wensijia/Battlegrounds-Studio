from __future__ import annotations

from typing import Any

DEFAULT_WEIGHTS: dict[str, float] = {
    "COMBAT_STARTED": 18.0,
    "COMBAT_ENDED": 12.0,
    "HERO_DAMAGED": 25.0,
    "GAME_ENDED": 20.0,
    "PLAYER_RESULT": 10.0,
    "MINION_PURCHASED": 8.0,
    "MINION_SOLD": 3.0,
    "SHOP_REROLLED": 1.0,
    "HERO_IDENTIFIED": 5.0,
    "TRIPLE_CREATED": 20.0,
    "REWARD_CANDIDATES_SHOWN": 2.0,
    "COMBAT_DAMAGE_SUMMARY": 3.0,
}

DEFAULT_OPTIONS: dict[str, float] = {
    "window_before_ms": 6000.0,
    "window_after_ms": 5000.0,
    "merge_gap_ms": 4000.0,
    "min_duration_ms": 10000.0,
    "max_duration_ms": 60000.0,
    "threshold": 35.0,
    "score_multiplier": 2.0,
    "consecutive_bonus": 1.25,
    "consecutive_window_ms": 4000.0,
    "max_segments": 6.0,
}


def default_rules() -> dict[str, Any]:
    return {"weights": dict(DEFAULT_WEIGHTS), "options": dict(DEFAULT_OPTIONS)}


def merge_rules(overrides: dict[str, Any] | None) -> dict[str, Any]:
    rules = default_rules()
    if not overrides:
        return rules
    weights = overrides.get("weights")
    if isinstance(weights, dict):
        for key, value in weights.items():
            if isinstance(value, (int, float)):
                rules["weights"][str(key)] = float(value)
    options = overrides.get("options")
    if isinstance(options, dict):
        for key, value in options.items():
            if isinstance(value, (int, float)):
                rules["options"][str(key)] = float(value)
    return rules
