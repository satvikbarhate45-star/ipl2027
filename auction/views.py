import json
import uuid
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.http import HttpResponseNotFound, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .constants import (
    DEFAULT_PURSE,
    FRANCHISES,
    FRANCHISE_MAP,
    MAX_PLAYERS_PER_TEAM,
    MAX_TEAMS,
    MIN_POOL_SIZE,
    MIN_TEAMS,
    ROLE_META,
    SQUAD_LIMIT,
)
from .models import (
    AuctionRoom,
    ChatMessage,
    Player,
    RoomPlayer,
    Team,
    TeamMember,
    generate_room_code,
)


@ensure_csrf_cookie
def lobby_view(request):
    """Home / Create vs. Join Auction Lobby."""
    players = list(Player.objects.all().order_by("pool_rank"))
    players_json = json.dumps([p.to_dict() for p in players])
    franchises_json = json.dumps(FRANCHISES)
    prefill_room = (request.GET.get("room") or "").strip().upper()
    return render(
        request,
        "auction/lobby.html",
        {
            "franchises": FRANCHISES,
            "franchises_json": franchises_json,
            "players_json": players_json,
            "player_count": len(players),
            "default_purse": int(DEFAULT_PURSE),
            "min_teams": MIN_TEAMS,
            "max_teams": MAX_TEAMS,
            "min_pool": MIN_POOL_SIZE,
            "max_pool": len(players),
            "squad_limit": SQUAD_LIMIT,
            "max_players_per_team": MAX_PLAYERS_PER_TEAM,
            "prefill_room": prefill_room,
            "role_meta": ROLE_META,
        },
    )


def room_view(request, room_code: str):
    """Main real-time 3-column / mobile bottom-tab Auction War Room."""
    code = room_code.strip().upper()
    room = AuctionRoom.objects.filter(room_code=code).first()
    if not room:
        return render(
            request,
            "auction/room_not_found.html",
            {"room_code": code},
            status=404,
        )
    return render(
        request,
        "auction/room.html",
        {
            "room": room,
            "room_code": room.room_code,
            "franchises_json": json.dumps(FRANCHISES),
            "role_meta_json": json.dumps(ROLE_META),
        },
    )


@require_GET
def health_check(request):
    return JsonResponse({"status": "ok", "service": "ipl-2027-auction"})


@require_GET
def api_players(request):
    players = [p.to_dict() for p in Player.objects.all().order_by("pool_rank")]
    return JsonResponse({"players": players, "count": len(players)})


@require_GET
def api_room_info(request, room_code: str):
    code = room_code.strip().upper()
    room = AuctionRoom.objects.filter(room_code=code).first()
    if not room:
        return JsonResponse(
            {"error": f"Room '{code}' not found. Check the code and try again."},
            status=404,
        )
    teams_info = []
    for t in room.teams.order_by("draft_order", "code"):
        members = list(t.members.all())
        has_captain = any(m.role == TeamMember.ROLE_CAPTAIN for m in members)
        meta = FRANCHISE_MAP.get(t.code, {})
        teams_info.append(
            {
                "id": t.id,
                "code": t.code,
                "name": t.name,
                "primary": meta.get("primary", "#38bdf8"),
                "secondary": meta.get("secondary", "#0f172a"),
                "logo": meta.get("logo", ""),
                "member_count": len(members),
                "has_captain": has_captain,
                "captain_name": next(
                    (m.display_name for m in members if m.role == TeamMember.ROLE_CAPTAIN),
                    None,
                ),
            }
        )
    pool_count = RoomPlayer.objects.filter(room=room).count()
    return JsonResponse(
        {
            "room_code": room.room_code,
            "status": room.status,
            "starting_purse": float(room.starting_purse),
            "pool_count": pool_count,
            "teams": teams_info,
        }
    )


@require_POST
def api_create_room(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body."}, status=400)

    team_codes = payload.get("teams") or []
    team_codes = [c.upper() for c in team_codes if c.upper() in FRANCHISE_MAP]
    # Deduplicate preserving order
    seen = set()
    unique_codes = []
    for c in team_codes:
        if c not in seen:
            seen.add(c)
            unique_codes.append(c)

    if len(unique_codes) < MIN_TEAMS or len(unique_codes) > MAX_TEAMS:
        return JsonResponse(
            {"error": f"Select between {MIN_TEAMS} and {MAX_TEAMS} participating franchises."},
            status=400,
        )

    try:
        purse = Decimal(str(payload.get("starting_purse", DEFAULT_PURSE))).quantize(
            Decimal("0.01")
        )
        if purse < Decimal("40.00") or purse > Decimal("500.00"):
            return JsonResponse(
                {"error": "Starting purse must be between ₹40 Cr and ₹500 Cr."},
                status=400,
            )
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"error": "Invalid starting purse amount."}, status=400)

    player_ids = payload.get("player_ids") or []
    try:
        player_ids = list({int(pid) for pid in player_ids})
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid player IDs."}, status=400)

    available_players_count = Player.objects.count()
    max_total_players = len(unique_codes) * MAX_PLAYERS_PER_TEAM
    min_required_pool = min(max_total_players, MIN_POOL_SIZE)

    if len(player_ids) < min_required_pool or len(player_ids) > available_players_count:
        return JsonResponse(
            {
                "error": (
                    f"Select between {min_required_pool} and {available_players_count} players "
                    f"(room capacity for {len(unique_codes)} teams is {max_total_players} sold players; selected {len(player_ids)})."
                )
            },
            status=400,
        )

    valid_players = list(Player.objects.filter(id__in=player_ids))
    if len(valid_players) < min_required_pool:
        return JsonResponse(
            {"error": f"Only {len(valid_players)} valid players matched. Need at least {min_required_pool}."},
            status=400,
        )

    host_name = (payload.get("host_name") or "").strip()[:32]
    if not host_name:
        return JsonResponse({"error": "Please enter your name (Team Owner Name)."}, status=400)
    host_team_code = (payload.get("host_team") or unique_codes[0]).upper()
    if host_team_code not in unique_codes:
        host_team_code = unique_codes[0]
    host_mode = (payload.get("host_mode") or "SQUAD").upper()
    if host_mode not in ("SOLO", "SQUAD"):
        host_mode = "SQUAD"

    member_id = str(uuid.uuid4())

    with transaction.atomic():
        room_code = generate_room_code()
        room = AuctionRoom.objects.create(
            room_code=room_code,
            host_member_id=member_id,
            starting_purse=purse,
            squad_limit=SQUAD_LIMIT,
            status=AuctionRoom.STATUS_WAITING,
        )

        host_team_obj = None
        for idx, code in enumerate(unique_codes):
            meta = FRANCHISE_MAP[code]
            t = Team.objects.create(
                room=room,
                code=code,
                name=meta["name"],
                starting_purse=purse,
                purse_remaining=purse,
                mode=host_mode if code == host_team_code else "SQUAD",
                draft_order=idx,
            )
            if code == host_team_code:
                host_team_obj = t

        TeamMember.objects.create(
            room=room,
            team=host_team_obj,
            member_id=member_id,
            display_name=host_name,
            role=TeamMember.ROLE_CAPTAIN,
            is_host=True,
            is_online=False,
        )

        RoomPlayer.objects.bulk_create(
            [RoomPlayer(room=room, player=p) for p in valid_players]
        )

        ChatMessage.objects.create(
            room=room,
            channel=ChatMessage.CHANNEL_SYSTEM,
            sender_name="Auctioneer",
            text=f"Room {room_code} created with {len(unique_codes)} teams, ₹{purse:.0f} Cr purse & {len(valid_players)} players. Share code to invite friends!",
            meta={"kind": "INFO"},
        )

    return JsonResponse(
        {
            "room_code": room.room_code,
            "redirect_url": f"/room/{room.room_code}/",
            "session": {
                "room_code": room.room_code,
                "team_id": host_team_obj.id,
                "team_code": host_team_obj.code,
                "member_id": member_id,
                "display_name": host_name,
                "role": TeamMember.ROLE_CAPTAIN,
                "is_host": True,
            },
        }
    )


@require_POST
def api_join_room(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body."}, status=400)

    room_code = (payload.get("room_code") or "").strip().upper()
    team_code = (payload.get("team_code") or "").strip().upper()
    display_name = (payload.get("display_name") or "").strip()[:32]
    join_mode = (payload.get("mode") or "SOLO").upper()  # SOLO / SQUAD
    desired_role = (payload.get("role") or "CAPTAIN").upper()  # CAPTAIN / ADVISOR
    existing_member_id = (payload.get("existing_member_id") or "").strip()

    if not room_code:
        return JsonResponse({"error": "Enter a Room Code."}, status=400)
    if not display_name:
        return JsonResponse({"error": "Enter your display name."}, status=400)

    room = AuctionRoom.objects.filter(room_code=room_code).first()
    if not room:
        return JsonResponse({"error": f"Room '{room_code}' does not exist."}, status=404)

    team = Team.objects.filter(room=room, code=team_code).first()
    if not team:
        return JsonResponse(
            {"error": f"Franchise '{team_code}' is not playing in {room_code}."},
            status=400,
        )

    with transaction.atomic():
        # Rejoin existing member session if still valid in same room & team
        if existing_member_id:
            existing = TeamMember.objects.filter(
                room=room, team=team, member_id=existing_member_id
            ).first()
            if existing:
                existing.display_name = display_name
                existing.save(update_fields=["display_name"])
                return JsonResponse(
                    {
                        "room_code": room.room_code,
                        "redirect_url": f"/room/{room.room_code}/",
                        "session": {
                            "room_code": room.room_code,
                            "team_id": team.id,
                            "team_code": team.code,
                            "member_id": existing.member_id,
                            "display_name": existing.display_name,
                            "role": existing.role,
                            "is_host": existing.is_host,
                        },
                    }
                )

        existing_captain = TeamMember.objects.filter(
            room=room, team=team, role=TeamMember.ROLE_CAPTAIN
        ).exists()
        existing_any = TeamMember.objects.filter(room=room, team=team).exists()

        # Always allow players to join their favorite team:
        # if occupied, automatically place them in War Room / Co-Owner (SQUAD) mode.
        if existing_any:
            effective_mode = "SQUAD"
            assigned_role = (
                TeamMember.ROLE_ADVISOR if existing_captain else TeamMember.ROLE_CAPTAIN
            )
        else:
            effective_mode = join_mode if join_mode in ("SOLO", "SQUAD") else "SOLO"
            assigned_role = (
                TeamMember.ROLE_CAPTAIN
                if (effective_mode == "SOLO" or not existing_captain or desired_role == "CAPTAIN")
                else TeamMember.ROLE_ADVISOR
            )

        if team.mode != effective_mode:
            team.mode = effective_mode
            team.save(update_fields=["mode"])

        member_id = str(uuid.uuid4())
        member = TeamMember.objects.create(
            room=room,
            team=team,
            member_id=member_id,
            display_name=display_name,
            role=assigned_role,
            is_host=False,
        )

    return JsonResponse(
        {
            "room_code": room.room_code,
            "redirect_url": f"/room/{room.room_code}/",
            "session": {
                "room_code": room.room_code,
                "team_id": team.id,
                "team_code": team.code,
                "member_id": member.member_id,
                "display_name": member.display_name,
                "role": member.role,
                "is_host": False,
            },
        }
    )

