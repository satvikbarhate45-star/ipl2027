"""
Squad evaluation out of 100 (Squad Balance, Value-for-Money, Star Power),
Awards (Most Expensive Buy, Best Value Buy), and Live "Suggest Needs" Assistant.
"""
from .constants import FRANCHISE_MAP, IDEAL_ROLE_TARGETS, ROLE_META


def compute_team_needs(team_data: dict, pool_role_counts: dict, squad_limit: int = 15) -> list[dict]:
    """
    Generate smart actionable war-room hints based on remaining purse,
    missing roles, and remaining pool inventory.
    """
    hints: list[dict] = []
    squad_count = team_data["squad_count"]
    purse = team_data["purse_remaining"]
    slots_left = max(0, squad_limit - squad_count)
    role_counts = team_data["role_counts"]

    if slots_left == 0:
        return [
            {
                "level": "success",
                "title": "Squad Complete (15/15)",
                "text": "Your roster is locked! Watch rivals finish and see final ratings.",
            }
        ]

    avg_budget = round(purse / slots_left, 2) if slots_left > 0 else 0

    # Role deficit priority checks
    for role_code in ("WK", "BOWL", "BAT", "AR"):
        meta = ROLE_META[role_code]
        have = role_counts.get(role_code, 0)
        target = IDEAL_ROLE_TARGETS[role_code]
        pool_left = pool_role_counts.get(role_code, 0)

        if have == 0:
            hints.append(
                {
                    "level": "urgent",
                    "title": f"0 {meta['label']} on roster",
                    "text": f"Target a {meta['short']} soon — {pool_left} left in the pool.",
                }
            )
        elif have < target["min"]:
            need = target["min"] - have
            hints.append(
                {
                    "level": "warn",
                    "title": f"Need {need} more {meta['short']}{'s' if need > 1 else ''}",
                    "text": f"Aim for at least {target['min']} {meta['label']} ({pool_left} remaining).",
                }
            )

    # Budget pacing advice
    min_reserve = max(0, (slots_left - 1) * 1.0)
    safe_max = max(0, round(purse - min_reserve, 2))
    if avg_budget < 2.2:
        hints.append(
            {
                "level": "warn",
                "title": "Tight Purse Alert",
                "text": f"Avg ₹{avg_budget:.2f} Cr/slot left. Hunt value picks around ₹1–3 Cr (safe max ₹{safe_max:.2f} Cr).",
            }
        )
    elif avg_budget >= 10.0:
        hints.append(
            {
                "level": "tip",
                "title": "War Chest Loaded",
                "text": f"Avg ₹{avg_budget:.2f} Cr/slot! You can push hard for marquee stars (safe max ₹{safe_max:.2f} Cr).",
            }
        )
    else:
        hints.append(
            {
                "level": "tip",
                "title": "Balanced Pace",
                "text": f"Avg ₹{avg_budget:.2f} Cr/slot across {slots_left} open slots (safe max ₹{safe_max:.2f} Cr).",
            }
        )

    return hints[:4]


def score_room_results(teams_serialized: list[dict], squad_limit: int = 15) -> dict:
    """
    Score every team out of 100 based on:
      - Squad Balance: 35 pts
      - Value-for-Money: 30 pts
      - Star Power: 35 pts
    Returns ranked leaderboard plus room-wide awards.
    """
    leaderboard = []
    all_buys = []

    for team in teams_serialized:
        players = team["players"]
        count = len(players)
        counts = team["role_counts"]

        if count == 0:
            leaderboard.append(
                {
                    "team_id": team["id"],
                    "code": team["code"],
                    "name": team["name"],
                    "meta": FRANCHISE_MAP.get(team["code"], {}),
                    "squad_count": 0,
                    "purse_remaining": team["purse_remaining"],
                    "spent_purse": team["spent_purse"],
                    "balance_score": 0.0,
                    "value_score": 0.0,
                    "star_score": 0.0,
                    "total_score": 0.0,
                    "grade": "D",
                    "top_buy": None,
                    "role_counts": counts,
                    "players_by_role": team["players_by_role"],
                    "players": [],
                }
            )
            continue

        # 1. Squad Balance (35 pts)
        # Completeness up to 12 pts + Role spread up to 23 pts
        completeness = min(1.0, count / squad_limit) * 12.0
        role_pts = 0.0
        weights = {"BAT": 6.0, "WK": 5.0, "AR": 6.0, "BOWL": 6.0}
        for role_code, weight in weights.items():
            target = IDEAL_ROLE_TARGETS[role_code]
            have = counts.get(role_code, 0)
            if target["min"] <= have <= target["max"]:
                role_pts += weight
            elif have == 0:
                role_pts += 0.0
            elif have < target["min"]:
                role_pts += weight * (have / target["min"]) * 0.75
            else:
                overflow = have - target["max"]
                role_pts += max(weight * 0.35, weight - overflow * 1.4)
        balance_score = round(min(35.0, completeness + role_pts), 1)

        # 2. Star Power (35 pts)
        ratings = sorted([p["star_rating"] for p in players], reverse=True)
        avg_rating = sum(ratings) / len(ratings)
        top_5_avg = sum(ratings[:5]) / min(5, len(ratings))
        # Map 68..94 avg to 10..35 scale blended with depth
        depth_factor = min(1.0, count / max(8, squad_limit * 0.75))
        raw_star = ((avg_rating - 66) / 26.0) * 20.0 + ((top_5_avg - 74) / 22.0) * 15.0
        star_score = round(max(4.0, min(35.0, raw_star * (0.65 + 0.35 * depth_factor))), 1)

        # 3. Value-for-Money (30 pts)
        total_projected = sum(max(1.0, p["projected_value"]) for p in players)
        total_spent = sum(max(1.0, p["sold_price"]) for p in players)
        value_ratio = total_projected / total_spent if total_spent > 0 else 1.0
        # Reward ratios around 0.8 -> 14 pts, 1.0 -> 20 pts, 1.35+ -> 30 pts
        raw_val = 20.0 + (value_ratio - 1.0) * 28.0
        value_score = round(max(4.0, min(30.0, raw_val)), 1)

        total_score = round(min(100.0, balance_score + star_score + value_score), 1)

        if total_score >= 85:
            grade = "S+"
        elif total_score >= 76:
            grade = "A+"
        elif total_score >= 68:
            grade = "A"
        elif total_score >= 58:
            grade = "B+"
        elif total_score >= 48:
            grade = "B"
        else:
            grade = "C"

        for p in players:
            buy_entry = {
                **p,
                "team_code": team["code"],
                "team_name": team["name"],
                "team_logo": FRANCHISE_MAP.get(team["code"], {}).get("logo", ""),
                "team_color": FRANCHISE_MAP.get(team["code"], {}).get("primary", "#38bdf8"),
                "value_surplus": round(p["projected_value"] - p["sold_price"], 2),
                "value_ratio": round(
                    p["projected_value"] / max(1.0, p["sold_price"]), 2
                ),
            }
            all_buys.append(buy_entry)

        leaderboard.append(
            {
                "team_id": team["id"],
                "code": team["code"],
                "name": team["name"],
                "meta": FRANCHISE_MAP.get(team["code"], {}),
                "squad_count": count,
                "purse_remaining": team["purse_remaining"],
                "spent_purse": team["spent_purse"],
                "balance_score": balance_score,
                "value_score": value_score,
                "star_score": star_score,
                "total_score": total_score,
                "grade": grade,
                "top_buy": team["top_buy"],
                "role_counts": counts,
                "players_by_role": team["players_by_role"],
                "players": players,
            }
        )

    leaderboard.sort(
        key=lambda x: (-x["total_score"], -x["star_score"], x["spent_purse"])
    )
    for idx, entry in enumerate(leaderboard, start=1):
        entry["rank"] = idx

    most_expensive = (
        max(all_buys, key=lambda b: (b["sold_price"], b["star_rating"]))
        if all_buys
        else None
    )
    best_value = (
        max(
            all_buys,
            key=lambda b: (b["value_surplus"], b["star_rating"]),
        )
        if all_buys
        else None
    )
    top_rated_buy = (
        max(all_buys, key=lambda b: (b["star_rating"], -b["sold_price"]))
        if all_buys
        else None
    )

    return {
        "leaderboard": leaderboard,
        "champion": leaderboard[0] if leaderboard else None,
        "most_expensive_buy": most_expensive,
        "best_value_buy": best_value,
        "top_rated_buy": top_rated_buy,
        "total_players_sold": len(all_buys),
        "total_spent": round(sum(b["sold_price"] for b in all_buys), 2),
    }

