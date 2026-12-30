"""
Shared database serializers and auction state builders used by both HTTP views
and the AsyncWebsocketConsumer.
"""
import time
from decimal import Decimal
from django.db import transaction

from .constants import (
    BASE_PRICE,
    BID_INCREMENT,
    FRANCHISE_MAP,
    ROLE_META,
    SQUAD_LIMIT,
    TIMER_DURATION_MS,
)
from .models import (
    AuctionRoom,
    Bid,
    ChatMessage,
    RoomPlayer,
    Team,
    TeamMember,
    TeamVote,
)
from .scoring import compute_team_needs, score_room_results


def now_ms() -> int:
    return int(time.time() * 1000)


def serialize_team(team: Team, sold_rps: list[RoomPlayer], members: list[TeamMember]) -> dict:
    players_data = []
    role_counts = {"BAT": 0, "WK": 0, "AR": 0, "BOWL": 0}
    players_by_role = {"BAT": [], "WK": [], "AR": [], "BOWL": []}

    for rp in sold_rps:
        p = rp.player
        p_dict = {
            **p.to_dict(),
            "sold_price": float(rp.sold_price or BASE_PRICE),
            "sold_order": rp.sold_order or 0,
        }
        players_data.append(p_dict)
        if p.role in role_counts:
            role_counts[p.role] += 1
            players_by_role[p.role].append(p_dict)

    players_data.sort(key=lambda x: (-x["sold_price"], x["name"]))
    for role_code in players_by_role:
        players_by_role[role_code].sort(key=lambda x: (-x["sold_price"], -x["star_rating"]))

    top_buy = players_data[0] if players_data else None
    meta = FRANCHISE_MAP.get(team.code, {})
    member_list = [
        {
            "member_id": m.member_id,
            "display_name": m.display_name,
            "role": m.role,
            "is_host": m.is_host,
            "is_online": m.is_online,
        }
        for m in members
    ]
    captain = next((m for m in member_list if m["role"] == "CAPTAIN"), None)
    spent = float(max(Decimal("0.00"), team.starting_purse - team.purse_remaining))
    remaining = float(team.purse_remaining)
    starting = float(team.starting_purse)

    return {
        "id": team.id,
        "code": team.code,
        "name": team.name,
        "short_name": meta.get("short_name", team.name),
        "primary": meta.get("primary", "#38bdf8"),
        "secondary": meta.get("secondary", "#0f172a"),
        "accent": meta.get("accent", "#7dd3fc"),
        "glow": meta.get("glow", "rgba(56,189,248,0.4)"),
        "text_on_primary": meta.get("text_on_primary", "#ffffff"),
        "confetti": meta.get("confetti", ["#38bdf8", "#ffffff"]),
        "logo": meta.get("logo", ""),
        "bg": meta.get("bg", ""),
        "starting_purse": starting,
        "purse_remaining": remaining,
        "spent_purse": spent,
        "purse_pct_remaining": round((remaining / starting) * 100, 1) if starting > 0 else 0,
        "mode": team.mode,
        "squad_count": len(players_data),
        "role_counts": role_counts,
        "players_by_role": players_by_role,
        "players": players_data,
        "top_buy": top_buy,
        "members": member_list,
        "captain_name": captain["display_name"] if captain else None,
        "has_captain": captain is not None,
    }


def compute_vote_summary(room_id: int, team_id: int, player_id: int | None) -> dict:
    if not player_id or not team_id:
        return {"BUY": 0, "DROP": 0, "MAX": 0, "max_avg": None, "votes": []}
    votes = list(
        TeamVote.objects.filter(
            room_id=room_id, team_id=team_id, player_id=player_id
        ).order_by("-updated_at")
    )
    counts = {"BUY": 0, "DROP": 0, "MAX": 0}
    max_values = []
    entries = []
    for v in votes:
        counts[v.vote_type] = counts.get(v.vote_type, 0) + 1
        mp = float(v.max_price) if v.max_price is not None else None
        if v.vote_type == "MAX" and mp is not None:
            max_values.append(mp)
        entries.append(
            {
                "member_id": v.member_id,
                "voter_name": v.voter_name,
                "vote_type": v.vote_type,
                "max_price": mp,
            }
        )
    max_avg = round(sum(max_values) / len(max_values), 2) if max_values else None
    return {
        "BUY": counts["BUY"],
        "DROP": counts["DROP"],
        "MAX": counts["MAX"],
        "max_avg": max_avg,
        "votes": entries,
    }


def get_pool_summary(room: AuctionRoom) -> dict:
    entries = list(
        RoomPlayer.objects.filter(room=room).select_related("player")
    )
    active_team_count = room.teams.count()
    max_total_players = active_team_count * room.squad_limit
    pool_role_counts = {"BAT": 0, "WK": 0, "AR": 0, "BOWL": 0}
    total = len(entries)
    remaining = 0
    sold = 0
    unsold = 0
    for rp in entries:
        if rp.status == RoomPlayer.STATUS_UNSOLD_POOL:
            remaining += 1
            pool_role_counts[rp.player.role] = pool_role_counts.get(rp.player.role, 0) + 1
        elif rp.status == RoomPlayer.STATUS_SOLD:
            sold += 1
        elif rp.status == RoomPlayer.STATUS_UNSOLD:
            unsold += 1
    return {
        "total": total,
        "remaining": remaining,
        "sold": sold,
        "unsold": unsold,
        "max_total_players": max_total_players,
        "role_counts": pool_role_counts,
    }


def build_room_snapshot(room_code: str, viewer_member_id: str | None = None) -> dict | None:
    try:
        room = AuctionRoom.objects.select_related(
            "current_player", "current_bidder", "turn_team"
        ).get(room_code=room_code)
    except AuctionRoom.DoesNotExist:
        return None

    teams = list(room.teams.all().order_by("draft_order", "code"))
    members = list(room.members.select_related("team").all())
    rps = list(
        RoomPlayer.objects.filter(room=room)
        .select_related("player", "sold_to")
        .order_by("sold_order", "player__pool_rank")
    )

    # Group sold players & members by team
    sold_by_team: dict[int, list[RoomPlayer]] = {t.id: [] for t in teams}
    members_by_team: dict[int, list[TeamMember]] = {t.id: [] for t in teams}
    recent_sold = []
    pool_role_counts = {"BAT": 0, "WK": 0, "AR": 0, "BOWL": 0}
    pool_remaining = 0
    pool_sold = 0
    pool_unsold = 0

    # Helper: map team_id -> "Owner1, Owner2" (Captain first)
    team_owners_map: dict[int, str] = {}
    for m in members:
        members_by_team.setdefault(m.team_id, []).append(m)
    for t in teams:
        t_mems = sorted(
            members_by_team.get(t.id, []),
            key=lambda x: (0 if x.role == "CAPTAIN" else 1, x.created_at),
        )
        team_owners_map[t.id] = ", ".join(m.display_name for m in t_mems)

    for rp in rps:
        if rp.status == RoomPlayer.STATUS_SOLD and rp.sold_to_id:
            sold_by_team.setdefault(rp.sold_to_id, []).append(rp)
            pool_sold += 1
            t_meta = FRANCHISE_MAP.get(rp.sold_to.code, {})
            recent_sold.append(
                {
                    **rp.player.to_dict(),
                    "team_code": rp.sold_to.code,
                    "owner_names": team_owners_map.get(rp.sold_to_id, ""),
                    "team_logo": t_meta.get("logo", ""),
                    "team_color": t_meta.get("primary", "#38bdf8"),
                    "sold_price": float(rp.sold_price or BASE_PRICE),
                    "sold_order": rp.sold_order or 0,
                }
            )
        elif rp.status == RoomPlayer.STATUS_UNSOLD_POOL:
            pool_remaining += 1
            pool_role_counts[rp.player.role] = pool_role_counts.get(rp.player.role, 0) + 1
        elif rp.status == RoomPlayer.STATUS_UNSOLD:
            pool_unsold += 1

    recent_sold.sort(key=lambda x: -x["sold_order"])

    teams_data = [
        serialize_team(t, sold_by_team.get(t.id, []), members_by_team.get(t.id, []))
        for t in teams
    ]

    viewer = None
    viewer_team_data = None
    if viewer_member_id:
        vm = next((m for m in members if m.member_id == viewer_member_id), None)
        if vm:
            viewer = {
                "member_id": vm.member_id,
                "display_name": vm.display_name,
                "team_id": vm.team_id,
                "team_code": vm.team.code,
                "role": vm.role,
                "is_captain": vm.is_captain,
                "is_host": vm.is_host,
            }
            viewer_team_data = next(
                (t for t in teams_data if t["id"] == vm.team_id), None
            )

    # Active bidding block
    current_player = room.current_player.to_dict() if room.current_player else None
    recent_bids = []
    if room.current_player:
        for b in (
            Bid.objects.filter(room=room, player=room.current_player)
            .select_related("team", "member")
            .order_by("-id")[:6]
        ):
            bm = FRANCHISE_MAP.get(b.team.code, {})
            recent_bids.append(
                {
                    "team_code": b.team.code,
                    "team_logo": bm.get("logo", ""),
                    "team_color": bm.get("primary", "#38bdf8"),
                    "amount": float(b.amount),
                    "bidder_name": b.member.display_name if b.member else b.team.code,
                }
            )

    current_bidder = None
    if room.current_bidder:
        cb_meta = FRANCHISE_MAP.get(room.current_bidder.code, {})
        cb_bidder_name = (
            recent_bids[0]["bidder_name"]
            if recent_bids and recent_bids[0]["team_code"] == room.current_bidder.code
            else team_owners_map.get(room.current_bidder.id, "")
        )
        current_bidder = {
            "id": room.current_bidder.id,
            "code": room.current_bidder.code,
            "name": room.current_bidder.name,
            "bidder_name": cb_bidder_name,
            "logo": cb_meta.get("logo", ""),
            "primary": cb_meta.get("primary", "#38bdf8"),
            "glow": cb_meta.get("glow", "rgba(56,189,248,0.45)"),
            "text_on_primary": cb_meta.get("text_on_primary", "#ffffff"),
        }

    next_bid_amount = (
        float(room.current_bid + BID_INCREMENT)
        if room.has_opening_bid
        else float(BASE_PRICE)
    )

    # Chat messages: global + system visible to all; team strictly filtered to viewer's team!
    global_messages = [
        m.to_dict()
        for m in ChatMessage.objects.filter(
            room=room,
            channel__in=[ChatMessage.CHANNEL_GLOBAL, ChatMessage.CHANNEL_SYSTEM],
        ).order_by("-id")[:60]
    ]
    global_messages.reverse()

    team_messages = []
    team_votes = {"BUY": 0, "DROP": 0, "MAX": 0, "max_avg": None, "votes": []}
    team_needs = []
    if viewer_team_data:
        team_messages = [
            m.to_dict()
            for m in ChatMessage.objects.filter(
                room=room,
                channel=ChatMessage.CHANNEL_TEAM,
                team_id=viewer_team_data["id"],
            ).order_by("-id")[:60]
        ]
        team_messages.reverse()
        team_votes = compute_vote_summary(
            room.id,
            viewer_team_data["id"],
            room.current_player_id,
        )
        team_needs = compute_team_needs(
            viewer_team_data, pool_role_counts, room.squad_limit
        )

    results = None
    if room.status == AuctionRoom.STATUS_FINISHED:
        results = score_room_results(teams_data, room.squad_limit)

    return {
        "type": "STATE_SNAPSHOT",
        "server_now": now_ms(),
        "room": {
            "code": room.room_code,
            "status": room.status,
            "starting_purse": float(room.starting_purse),
            "squad_limit": room.squad_limit,
            "max_total_players": len(teams) * room.squad_limit,
            "base_price": float(BASE_PRICE),
            "bid_increment": float(BID_INCREMENT),
            "timer_duration_ms": TIMER_DURATION_MS,
            "host_member_id": room.host_member_id,
            "turn_team_code": room.turn_team.code if room.turn_team else None,
            "round_number": room.round_number,
            "current_player": current_player,
            "current_bid": float(room.current_bid),
            "has_opening_bid": room.has_opening_bid,
            "next_bid_amount": next_bid_amount,
            "current_bidder": current_bidder,
            "timer_ends_at": room.timer_ends_at,
            "is_paused": room.is_paused,
            "paused_remaining_ms": room.paused_remaining_ms,
            "recent_bids": recent_bids,
            "last_result": room.last_result_json or None,
        },
        "pool": {
            "total": len(rps),
            "remaining": pool_remaining,
            "sold": pool_sold,
            "unsold": pool_unsold,
            "max_total_players": len(teams) * room.squad_limit,
            "role_counts": pool_role_counts,
        },
        "teams": teams_data,
        "recent_sold": recent_sold[:20],
        "global_messages": global_messages,
        "team_messages": team_messages,
        "team_votes": team_votes,
        "team_needs": team_needs,
        "viewer": viewer,
        "results": results,
    }


def check_auto_finish(room: AuctionRoom) -> bool:
    """
    Return True when either:
      - All active teams reach squad_limit (total_sold >= active_team_count * 15), OR
      - No unsold players remain in the pool and no player is live on the block.
    """
    active_team_count = room.teams.count()
    if active_team_count == 0:
        return False
    max_total_players = active_team_count * room.squad_limit
    total_sold = RoomPlayer.objects.filter(
        room=room, status=RoomPlayer.STATUS_SOLD
    ).count()
    if total_sold >= max_total_players:
        return True
    remaining = RoomPlayer.objects.filter(
        room=room, status=RoomPlayer.STATUS_UNSOLD_POOL
    ).count()
    return remaining == 0 and room.current_player_id is None


def finalize_active_player_sync(room_code: str, expected_player_id: int | None = None, expected_timer: int | None = None) -> dict | None:
    """
    Atomically finalize the current player as SOLD or UNSOLD if the timer has expired.
    Returns event payload dict if finalized, otherwise None (e.g. a late valid bid extended the timer).
    """
    with transaction.atomic():
        try:
            room = AuctionRoom.objects.select_for_update(of=("self",)).select_related(
                "current_player", "current_bidder"
            ).get(room_code=room_code)
        except AuctionRoom.DoesNotExist:
            return None

        if room.status != AuctionRoom.STATUS_LIVE or not room.current_player_id or room.is_paused:
            return None

        if expected_player_id is not None and room.current_player_id != expected_player_id:
            return None

        if expected_timer is not None and room.timer_ends_at != expected_timer:
            # A newer bid reset the timer — abort stale finalization!
            return None

        if room.timer_ends_at and now_ms() < room.timer_ends_at - 80:
            return None

        player = room.current_player
        rp = RoomPlayer.objects.select_for_update().filter(
            room=room, player=player
        ).first()
        if not rp or rp.status != RoomPlayer.STATUS_LIVE:
            return None

        teams = list(room.teams.order_by("draft_order", "code"))

        if room.has_opening_bid and room.current_bidder_id:
            # SOLD!
            winner = Team.objects.select_for_update().get(id=room.current_bidder_id)
            final_price = room.current_bid
            winner.purse_remaining = max(Decimal("0.00"), winner.purse_remaining - final_price)
            winner.save(update_fields=["purse_remaining"])

            rp.status = RoomPlayer.STATUS_SOLD
            rp.sold_to = winner
            rp.sold_price = final_price
            rp.sold_order = room.round_number
            rp.save(update_fields=["status", "sold_to", "sold_price", "sold_order"])

            w_meta = FRANCHISE_MAP.get(winner.code, {})
            winner_members = list(
                TeamMember.objects.filter(room=room, team=winner).order_by("role", "created_at")
            )
            winner_owners = ", ".join(m.display_name for m in winner_members)
            winner_label = f"{winner.code} • {winner_owners}" if winner_owners else winner.code
            result_data = {
                "outcome": "SOLD",
                "player": player.to_dict(),
                "team": {
                    "id": winner.id,
                    "code": winner.code,
                    "name": winner.name,
                    "owner_names": winner_owners,
                    "logo": w_meta.get("logo", ""),
                    "primary": w_meta.get("primary", "#38bdf8"),
                    "confetti": w_meta.get("confetti", ["#38bdf8", "#ffffff"]),
                },
                "price": float(final_price),
                "round_number": room.round_number,
                "timestamp": now_ms(),
            }
            sys_msg = ChatMessage.objects.create(
                room=room,
                team=winner,
                channel=ChatMessage.CHANNEL_SYSTEM,
                sender_name="Auctioneer",
                sender_team_code=winner.code,
                text=f"SOLD: {player.name} → {winner_label} for ₹{final_price:.2f} Cr",
                meta={
                    "kind": "SOLD",
                    "player_name": player.name,
                    "player_role": player.role,
                    "player_image": player.image_url,
                    "player_avatar": player.default_avatar,
                    "team_code": winner.code,
                    "owner_names": winner_owners,
                    "team_logo": w_meta.get("logo", ""),
                    "team_color": w_meta.get("primary", "#38bdf8"),
                    "price": float(final_price),
                },
            )
        else:
            # UNSOLD!
            rp.status = RoomPlayer.STATUS_UNSOLD
            rp.save(update_fields=["status"])
            result_data = {
                "outcome": "UNSOLD",
                "player": player.to_dict(),
                "team": None,
                "price": 0.0,
                "round_number": room.round_number,
                "timestamp": now_ms(),
            }
            sys_msg = ChatMessage.objects.create(
                room=room,
                channel=ChatMessage.CHANNEL_SYSTEM,
                sender_name="Auctioneer",
                text=f"UNSOLD: {player.name} received no bids at ₹{BASE_PRICE:.2f} Cr",
                meta={
                    "kind": "UNSOLD",
                    "player_name": player.name,
                    "player_role": player.role,
                    "player_image": player.image_url,
                    "player_avatar": player.default_avatar,
                },
            )

        # Rotate turn team among teams with open slots
        room.current_player = None
        room.current_bidder = None
        room.current_bid = BASE_PRICE
        room.has_opening_bid = False
        room.timer_ends_at = None
        room.last_result_json = result_data

        if teams:
            idx = 0
            if room.turn_team_id:
                ids = [t.id for t in teams]
                if room.turn_team_id in ids:
                    idx = (ids.index(room.turn_team_id) + 1) % len(teams)
            room.turn_team = teams[idx]

        # Check completion
        finished = check_auto_finish(room)
        if finished:
            room.status = AuctionRoom.STATUS_FINISHED

        room.save()

        return {
            "result": result_data,
            "system_message": sys_msg.to_dict(),
            "finished": finished,
        }

