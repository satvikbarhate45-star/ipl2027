"""
Django Channels AsyncWebsocketConsumer for real-time IPL 2027 Auction rooms.
- Timestamp-based 11-second timer (sends `timer_ends_at`, never ticks every second).
- Server-side asyncio task finalizes SOLD/UNSOLD when timer expires.
- Strict private channel group per franchise for War Room chat & voting.
- Instant full state snapshot on join / reconnect.
"""
import asyncio
import json
import random
from decimal import Decimal, InvalidOperation

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.db import transaction
from django.utils import timezone

from .constants import (
    BASE_PRICE,
    BID_INCREMENT,
    FRANCHISE_MAP,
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
from .serializers import (
    build_room_snapshot,
    compute_vote_summary,
    finalize_active_player_sync,
    get_pool_summary,
    now_ms,
    serialize_team,
)

# Module-level timer handles for active rooms on this Daphne instance
_ACTIVE_TIMERS: dict[str, asyncio.Task] = {}


def _cancel_room_timer(room_code: str):
    task = _ACTIVE_TIMERS.pop(room_code, None)
    if task and not task.done():
        task.cancel()


class AuctionConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.room_code = self.scope["url_route"]["kwargs"]["room_code"].upper()
        self.room_group = f"auction_{self.room_code}"
        self.team_group = None
        self.member_id = None
        self.team_id = None
        self.team_code = None

        await self.channel_layer.group_add(self.room_group, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if self.room_group:
            await self.channel_layer.group_discard(self.room_group, self.channel_name)
        if self.team_group:
            await self.channel_layer.group_discard(self.team_group, self.channel_name)
        if self.member_id:
            updated = await self._set_member_online(self.member_id, False)
            if updated:
                await self.channel_layer.group_send(
                    self.room_group,
                    {
                        "type": "broadcast_event",
                        "payload": {
                            "type": "PRESENCE_UPDATE",
                            "member_id": self.member_id,
                            "team_code": self.team_code,
                            "is_online": False,
                        },
                    },
                )

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            await self._send_error("Invalid message format.")
            return

        action = (data.get("type") or "").upper()

        if action == "JOIN_ROOM":
            await self._handle_join(data)
        elif action == "START_AUCTION":
            await self._handle_start()
        elif action == "NOMINATE_PLAYER":
            await self._handle_nominate(data.get("player_id"))
        elif action == "RANDOM_PLAYER":
            await self._handle_random_player()
        elif action == "PLACE_BID":
            await self._handle_place_bid()
        elif action == "TEAM_VOTE":
            await self._handle_team_vote(data)
        elif action == "SEND_CHAT":
            await self._handle_send_chat(data)
        elif action == "GET_POOL":
            await self._handle_get_pool(data)
        elif action == "PASS_CAPTAIN":
            await self._handle_pass_captain(data.get("target_member_id"))
        elif action == "SWITCH_TEAM":
            await self._handle_switch_team(data.get("team_code"))
        elif action == "PAUSE_AUCTION":
            await self._handle_pause_auction()
        elif action == "RESUME_AUCTION":
            await self._handle_resume_auction()
        elif action == "END_AUCTION":
            await self._handle_end_auction()
        elif action == "REQUEST_SNAPSHOT":
            await self._send_snapshot()
        elif action == "PING":
            await self.send(text_data=json.dumps({"type": "PONG", "server_now": now_ms()}))
        else:
            await self._send_error(f"Unknown action: {action}")

    # ---------------- Event Handlers ----------------

    async def _handle_join(self, data: dict):
        member_id = (data.get("member_id") or "").strip()
        if not member_id:
            await self._send_error("Missing member session ID.")
            return

        # Catch up if a live player's timer expired while everyone was reconnecting
        stale_finalized = await database_sync_to_async(finalize_active_player_sync)(
            self.room_code
        )
        if stale_finalized:
            await self._broadcast_finalized_result(stale_finalized)

        member_info = await self._join_member_db(
            self.room_code, member_id, (data.get("display_name") or "").strip()[:32]
        )
        if not member_info:
            await self.send(
                text_data=json.dumps(
                    {
                        "type": "ERROR",
                        "code": "NOT_IN_ROOM",
                        "message": "Your session was not found in this room. Please rejoin from the lobby.",
                    }
                )
            )
            return

        # Switch private team group safely if reconnecting
        new_team_group = f"auction_{self.room_code}_team_{member_info['team_id']}"
        if self.team_group and self.team_group != new_team_group:
            await self.channel_layer.group_discard(self.team_group, self.channel_name)

        self.member_id = member_info["member_id"]
        self.team_id = member_info["team_id"]
        self.team_code = member_info["team_code"]
        self.team_group = new_team_group

        await self.channel_layer.group_add(self.team_group, self.channel_name)

        # Ensure server-side timer task is running if a player is currently live
        snapshot = await database_sync_to_async(build_room_snapshot)(
            self.room_code, self.member_id
        )
        if snapshot:
            room_state = snapshot["room"]
            if (
                room_state["status"] == "LIVE"
                and not room_state.get("is_paused")
                and room_state["current_player"]
                and room_state["timer_ends_at"]
            ):
                if self.room_code not in _ACTIVE_TIMERS or _ACTIVE_TIMERS[self.room_code].done():
                    self._schedule_timer(
                        room_state["current_player"]["id"],
                        room_state["timer_ends_at"],
                    )
            await self.send(text_data=json.dumps(snapshot))

        # Broadcast updated member presence to whole room
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "PRESENCE_UPDATE",
                    "member_id": self.member_id,
                    "team_code": self.team_code,
                    "display_name": member_info["display_name"],
                    "role": member_info["role"],
                    "is_online": True,
                },
            },
        )
        # Also send refreshed team members list
        teams_payload = await self._get_teams_light(self.room_code)
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {"type": "ROSTER_UPDATED", "teams": teams_payload},
            },
        )

    async def _handle_start(self):
        res = await self._start_auction_db(self.room_code, self.member_id)
        if "error" in res:
            await self._send_error(res["error"])
            return
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "AUCTION_STARTED",
                    "status": "LIVE",
                    "turn_team_code": res["turn_team_code"],
                    "system_message": res["system_message"],
                    "server_now": now_ms(),
                },
            },
        )

    async def _handle_nominate(self, player_id):
        if not player_id:
            await self._send_error("Please select a valid player.")
            return
        res = await self._nominate_player_db(
            self.room_code, self.member_id, int(player_id)
        )
        if "error" in res:
            await self._send_error(res["error"])
            return
        self._schedule_timer(res["player"]["id"], res["timer_ends_at"])
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "PLAYER_NOMINATED",
                    "player": res["player"],
                    "current_bid": res["current_bid"],
                    "next_bid_amount": res["next_bid_amount"],
                    "has_opening_bid": False,
                    "timer_ends_at": res["timer_ends_at"],
                    "round_number": res["round_number"],
                    "pool": res["pool"],
                    "system_message": res["system_message"],
                    "server_now": now_ms(),
                },
            },
        )

    async def _handle_random_player(self):
        res = await self._nominate_player_db(
            self.room_code, self.member_id, None
        )
        if "error" in res:
            await self._send_error(res["error"])
            return
        self._schedule_timer(res["player"]["id"], res["timer_ends_at"])
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "PLAYER_NOMINATED",
                    "player": res["player"],
                    "current_bid": res["current_bid"],
                    "next_bid_amount": res["next_bid_amount"],
                    "has_opening_bid": False,
                    "timer_ends_at": res["timer_ends_at"],
                    "round_number": res["round_number"],
                    "pool": res["pool"],
                    "system_message": res["system_message"],
                    "server_now": now_ms(),
                },
            },
        )

    async def _handle_place_bid(self):
        if not self.member_id:
            await self._send_error("You must join the room before bidding.")
            return
        res = await self._place_bid_db(self.room_code, self.member_id)
        if "error" in res:
            await self._send_error(res["error"])
            return
        # Reset server-side timer task to match new timer_ends_at
        self._schedule_timer(res["player_id"], res["timer_ends_at"])
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "BID_PLACED",
                    "player_id": res["player_id"],
                    "current_bid": res["current_bid"],
                    "next_bid_amount": res["next_bid_amount"],
                    "has_opening_bid": True,
                    "current_bidder": res["current_bidder"],
                    "bidder_name": res["bidder_name"],
                    "timer_ends_at": res["timer_ends_at"],
                    "recent_bids": res["recent_bids"],
                    "server_now": now_ms(),
                },
            },
        )

    async def _handle_team_vote(self, data: dict):
        if not self.member_id or not self.team_group:
            await self._send_error("Join a team first to vote.")
            return
        vote_type = (data.get("vote_type") or "").upper()
        max_price_raw = data.get("max_price")
        res = await self._save_team_vote_db(
            self.room_code, self.member_id, vote_type, max_price_raw
        )
        if "error" in res:
            await self._send_error(res["error"])
            return
        # STRICTLY private to the same franchise!
        await self.channel_layer.group_send(
            self.team_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "TEAM_VOTE_UPDATE",
                    "team_id": self.team_id,
                    "player_id": res["player_id"],
                    "team_votes": res["team_votes"],
                },
            },
        )

    async def _handle_send_chat(self, data: dict):
        if not self.member_id:
            await self._send_error("Join the room to chat.")
            return
        channel = (data.get("channel") or "GLOBAL").upper()
        text = (data.get("text") or "").strip()[:450]
        if not text:
            return
        if channel not in (ChatMessage.CHANNEL_GLOBAL, ChatMessage.CHANNEL_TEAM):
            channel = ChatMessage.CHANNEL_GLOBAL

        msg = await self._create_chat_message_db(
            self.room_code, self.member_id, channel, text
        )
        if not msg:
            return

        if channel == ChatMessage.CHANNEL_TEAM and self.team_group:
            # STRICTLY private to teammates of the same franchise!
            await self.channel_layer.group_send(
                self.team_group,
                {
                    "type": "broadcast_event",
                    "payload": {"type": "CHAT_MESSAGE", "message": msg},
                },
            )
        else:
            await self.channel_layer.group_send(
                self.room_group,
                {
                    "type": "broadcast_event",
                    "payload": {"type": "CHAT_MESSAGE", "message": msg},
                },
            )

    async def _handle_get_pool(self, data: dict):
        role_filter = (data.get("role") or "ALL").upper()
        search = (data.get("search") or "").strip().lower()
        players = await self._get_pool_players_db(self.room_code, role_filter, search)
        await self.send(
            text_data=json.dumps(
                {"type": "POOL_DATA", "role": role_filter, "players": players}
            )
        )

    async def _handle_pass_captain(self, target_member_id: str | None):
        if not target_member_id:
            return
        res = await self._pass_captain_db(
            self.room_code, self.member_id, target_member_id
        )
        if "error" in res:
            await self._send_error(res["error"])
            return
        teams_payload = await self._get_teams_light(self.room_code)
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "CAPTAIN_CHANGED",
                    "team_code": res["team_code"],
                    "new_captain_id": res["new_captain_id"],
                    "new_captain_name": res["new_captain_name"],
                    "teams": teams_payload,
                },
            },
        )

    async def _handle_switch_team(self, target_team_code: str | None):
        if not self.member_id:
            await self._send_error("You must join the room first.")
            return
        code = (target_team_code or "").strip().upper()
        if not code:
            await self._send_error("Please select a valid team.")
            return
        res = await self._switch_team_db(self.room_code, self.member_id, code)
        if "error" in res:
            await self._send_error(res["error"])
            return

        if res.get("unchanged"):
            return

        # Move this socket's private War Room channel group cleanly
        new_team_group = f"auction_{self.room_code}_team_{res['new_team_id']}"
        if self.team_group and self.team_group != new_team_group:
            await self.channel_layer.group_discard(self.team_group, self.channel_name)
        self.team_id = res["new_team_id"]
        self.team_code = res["new_team_code"]
        self.team_group = new_team_group
        await self.channel_layer.group_add(self.team_group, self.channel_name)

        # Send full snapshot directly to switcher so theme, role & War Room update immediately
        await self._send_snapshot()

        # Broadcast updated roster to everyone in the room
        teams_payload = await self._get_teams_light(self.room_code)
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "TEAM_SWITCHED",
                    "member_id": self.member_id,
                    "display_name": res["display_name"],
                    "old_team_code": res["old_team_code"],
                    "new_team_code": res["new_team_code"],
                    "new_role": res["new_role"],
                    "teams": teams_payload,
                },
            },
        )

    async def _handle_pause_auction(self):
        res = await self._pause_auction_db(self.room_code, self.member_id)
        if "error" in res:
            await self._send_error(res["error"])
            return
        _cancel_room_timer(self.room_code)
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "AUCTION_PAUSED",
                    "is_paused": True,
                    "paused_remaining_ms": res["paused_remaining_ms"],
                    "server_now": now_ms(),
                },
            },
        )

    async def _handle_resume_auction(self):
        res = await self._resume_auction_db(self.room_code, self.member_id)
        if "error" in res:
            await self._send_error(res["error"])
            return
        if res["player_id"] and res["timer_ends_at"]:
            self._schedule_timer(res["player_id"], res["timer_ends_at"])
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "AUCTION_RESUMED",
                    "is_paused": False,
                    "timer_ends_at": res["timer_ends_at"],
                    "paused_remaining_ms": None,
                    "server_now": now_ms(),
                },
            },
        )

    async def _handle_end_auction(self):
        res = await self._end_auction_db(self.room_code, self.member_id)
        if "error" in res:
            await self._send_error(res["error"])
            return
        _cancel_room_timer(self.room_code)
        await self.channel_layer.group_send(
            self.room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "AUCTION_FINISHED",
                    "results": res["results"],
                    "system_message": res["system_message"],
                },
            },
        )

    # ---------------- Timer Task ----------------

    def _schedule_timer(self, player_id: int, timer_ends_at: int):
        _cancel_room_timer(self.room_code)
        room_code = self.room_code
        channel_layer = self.channel_layer
        room_group = self.room_group

        async def _timer_coro():
            delay = max(0.05, (timer_ends_at - now_ms()) / 1000.0 + 0.14)
            try:
                await asyncio.sleep(delay)
                outcome = await database_sync_to_async(finalize_active_player_sync)(
                    room_code, player_id, timer_ends_at
                )
                if not outcome:
                    return
                await AuctionConsumer._static_broadcast_result(
                    channel_layer, room_group, room_code, outcome
                )
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                print(f"[Timer Error {room_code}] {exc}")

        _ACTIVE_TIMERS[room_code] = asyncio.create_task(_timer_coro())

    async def _broadcast_finalized_result(self, outcome: dict):
        await AuctionConsumer._static_broadcast_result(
            self.channel_layer, self.room_group, self.room_code, outcome
        )

    @staticmethod
    async def _static_broadcast_result(channel_layer, room_group, room_code, outcome: dict):
        extra = await database_sync_to_async(AuctionConsumer._build_post_result_state)(
            room_code, outcome["finished"]
        )
        await channel_layer.group_send(
            room_group,
            {
                "type": "broadcast_event",
                "payload": {
                    "type": "PLAYER_RESULT",
                    "result": outcome["result"],
                    "system_message": outcome["system_message"],
                    "finished": outcome["finished"],
                    "teams": extra["teams"],
                    "pool": extra["pool"],
                    "recent_sold": extra["recent_sold"],
                    "turn_team_code": extra["turn_team_code"],
                    "results": extra["results"],
                    "team_needs_map": extra["team_needs_map"],
                    "server_now": now_ms(),
                },
            },
        )

    # ---------------- Group Dispatch & Helpers ----------------

    async def broadcast_event(self, event):
        await self.send(text_data=json.dumps(event["payload"]))

    async def _send_snapshot(self):
        snap = await database_sync_to_async(build_room_snapshot)(
            self.room_code, self.member_id
        )
        if snap:
            await self.send(text_data=json.dumps(snap))

    async def _send_error(self, message: str):
        await self.send(
            text_data=json.dumps({"type": "ERROR", "message": message})
        )

    # ---------------- Database Sync Helpers ----------------

    @staticmethod
    def _build_post_result_state(room_code: str, finished: bool) -> dict:
        room = AuctionRoom.objects.select_related("turn_team").get(room_code=room_code)
        teams = list(room.teams.order_by("draft_order", "code"))
        members = list(room.members.all())
        rps = list(
            RoomPlayer.objects.filter(room=room)
            .select_related("player", "sold_to")
            .order_by("-sold_order")
        )
        sold_by_team: dict[int, list[RoomPlayer]] = {t.id: [] for t in teams}
        members_by_team: dict[int, list[TeamMember]] = {t.id: [] for t in teams}
        recent_sold = []
        pool_summary = get_pool_summary(room)

        for m in members:
            members_by_team.setdefault(m.team_id, []).append(m)
        team_owners_map = {
            t.id: ", ".join(
                m.display_name
                for m in sorted(
                    members_by_team.get(t.id, []),
                    key=lambda x: (0 if x.role == "CAPTAIN" else 1, x.created_at),
                )
            )
            for t in teams
        }
        for rp in rps:
            if rp.status == RoomPlayer.STATUS_SOLD and rp.sold_to_id:
                sold_by_team.setdefault(rp.sold_to_id, []).append(rp)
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

        teams_data = [
            serialize_team(t, sold_by_team.get(t.id, []), members_by_team.get(t.id, []))
            for t in teams
        ]
        team_needs_map = {
            t["code"]: compute_team_needs(t, pool_summary["role_counts"], room.squad_limit)
            for t in teams_data
        }
        results = score_room_results(teams_data, room.squad_limit) if finished else None
        return {
            "teams": teams_data,
            "pool": pool_summary,
            "recent_sold": recent_sold[:20],
            "turn_team_code": room.turn_team.code if room.turn_team else None,
            "results": results,
            "team_needs_map": team_needs_map,
        }

    @database_sync_to_async
    def _join_member_db(
        self, room_code: str, member_id: str, display_name: str = ""
    ) -> dict | None:
        m = (
            TeamMember.objects.select_related("room", "team")
            .filter(room__room_code=room_code, member_id=member_id)
            .first()
        )
        if not m:
            return None
        update_fields = ["is_online", "last_seen"]
        m.is_online = True
        m.last_seen = timezone.now()
        if display_name and display_name != m.display_name:
            m.display_name = display_name
            update_fields.append("display_name")
        m.save(update_fields=update_fields)
        return {
            "member_id": m.member_id,
            "team_id": m.team_id,
            "team_code": m.team.code,
            "display_name": m.display_name,
            "role": m.role,
            "is_host": m.is_host,
        }

    @database_sync_to_async
    def _set_member_online(self, member_id: str, online: bool) -> bool:
        updated = TeamMember.objects.filter(member_id=member_id).update(
            is_online=online, last_seen=timezone.now()
        )
        return updated > 0

    @database_sync_to_async
    def _get_teams_light(self, room_code: str) -> list[dict]:
        try:
            room = AuctionRoom.objects.get(room_code=room_code)
        except AuctionRoom.DoesNotExist:
            return []
        teams = list(room.teams.order_by("draft_order", "code"))
        members = list(room.members.all())
        rps = list(
            RoomPlayer.objects.filter(room=room, status=RoomPlayer.STATUS_SOLD)
            .select_related("player", "sold_to")
        )
        sold_by_team: dict[int, list[RoomPlayer]] = {t.id: [] for t in teams}
        members_by_team: dict[int, list[TeamMember]] = {t.id: [] for t in teams}
        for rp in rps:
            if rp.sold_to_id:
                sold_by_team.setdefault(rp.sold_to_id, []).append(rp)
        for m in members:
            members_by_team.setdefault(m.team_id, []).append(m)
        return [
            serialize_team(t, sold_by_team.get(t.id, []), members_by_team.get(t.id, []))
            for t in teams
        ]

    @database_sync_to_async
    def _start_auction_db(self, room_code: str, member_id: str | None) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.select_for_update().get(room_code=room_code)
            if room.host_member_id != member_id:
                return {"error": "Only the Host can start the auction."}
            if room.status != AuctionRoom.STATUS_WAITING:
                return {"error": "Auction has already started."}
            first_team = room.teams.order_by("draft_order", "code").first()
            room.status = AuctionRoom.STATUS_LIVE
            room.turn_team = first_team
            room.save(update_fields=["status", "turn_team", "updated_at"])

            sys_msg = ChatMessage.objects.create(
                room=room,
                channel=ChatMessage.CHANNEL_SYSTEM,
                sender_name="Auctioneer",
                text=f"AUCTION IS LIVE! Nominate a player manually or click PICK RANDOM to begin.",
                meta={"kind": "INFO"},
            )
            return {
                "turn_team_code": first_team.code if first_team else None,
                "system_message": sys_msg.to_dict(),
            }

    @database_sync_to_async
    def _nominate_player_db(
        self, room_code: str, member_id: str | None, player_id: int | None
    ) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.select_for_update(of=("self",)).select_related("turn_team").get(
                room_code=room_code
            )
            if room.status != AuctionRoom.STATUS_LIVE:
                return {"error": "Auction is not live yet."}
            if room.is_paused:
                return {"error": "Auction is currently paused. Resume to nominate players."}
            if room.current_player_id:
                return {"error": "A player is already on the auction block!"}

            active_team_count = room.teams.count()
            max_total_players = active_team_count * room.squad_limit
            total_sold = RoomPlayer.objects.filter(
                room=room, status=RoomPlayer.STATUS_SOLD
            ).count()
            if total_sold >= max_total_players:
                return {
                    "error": f"All active teams have completed their {room.squad_limit}/{room.squad_limit} squads ({total_sold}/{max_total_players})!"
                }

            member = TeamMember.objects.select_related("team").filter(
                room=room, member_id=member_id
            ).first()
            if not member:
                return {"error": "You are not part of this room."}

            # Host OR current turn team captain can nominate (fallback: allow random pick if host/captain)
            is_allowed = member.is_host or (
                room.turn_team_id == member.team_id and member.is_captain
            )
            if not is_allowed:
                turn_label = room.turn_team.code if room.turn_team else "the Host"
                return {
                    "error": f"Waiting for Host or {turn_label} Captain to nominate the next player."
                }

            qs = RoomPlayer.objects.select_for_update(of=("self",)).select_related("player").filter(
                room=room, status=RoomPlayer.STATUS_UNSOLD_POOL
            )
            if player_id is not None:
                rp = qs.filter(player_id=player_id).first()
                if not rp:
                    return {"error": "Selected player is no longer available in the pool."}
            else:
                candidates = list(qs)
                if not candidates:
                    return {"error": "No unsold players left in the pool!"}
                rp = random.choice(candidates)

            rp.status = RoomPlayer.STATUS_LIVE
            rp.save(update_fields=["status"])

            timer_ends_at = now_ms() + TIMER_DURATION_MS
            room.current_player = rp.player
            room.current_bid = BASE_PRICE
            room.has_opening_bid = False
            room.current_bidder = None
            room.timer_ends_at = timer_ends_at
            room.round_number += 1
            room.last_result_json = {}
            room.save()

            # Clear old votes for this player just in case
            TeamVote.objects.filter(room=room, player=rp.player).delete()

            pick_tag = "Random Pick" if player_id is None else f"Nominated by {member.team.code}"
            sys_msg = ChatMessage.objects.create(
                room=room,
                channel=ChatMessage.CHANNEL_SYSTEM,
                sender_name="Auctioneer",
                text=f"ON THE BLOCK: {rp.player.name} ({rp.player.role_short}, ★{rp.player.star_rating}) — Base ₹{BASE_PRICE:.2f} Cr ({pick_tag})",
                meta={
                    "kind": "NOMINATE",
                    "player_name": rp.player.name,
                    "player_role": rp.player.role,
                    "player_image": rp.player.image_url,
                    "player_avatar": rp.player.default_avatar,
                    "star_rating": rp.player.star_rating,
                },
            )

            return {
                "player": rp.player.to_dict(),
                "current_bid": float(BASE_PRICE),
                "next_bid_amount": float(BASE_PRICE),
                "timer_ends_at": timer_ends_at,
                "round_number": room.round_number,
                "pool": get_pool_summary(room),
                "system_message": sys_msg.to_dict(),
            }

    @database_sync_to_async
    def _place_bid_db(self, room_code: str, member_id: str) -> dict:
        with transaction.atomic():
            room = (
                AuctionRoom.objects.select_for_update(of=("self",))
                .select_related("current_player", "current_bidder")
                .get(room_code=room_code)
            )
            if room.status != AuctionRoom.STATUS_LIVE or not room.current_player_id:
                return {"error": "No active player on the block."}
            if room.is_paused:
                return {"error": "Auction is paused for a break. Bidding resumes shortly!"}

            if not room.timer_ends_at or now_ms() >= room.timer_ends_at:
                return {"error": "Timer expired! Finalizing player..."}

            member = (
                TeamMember.objects.select_related("team")
                .filter(room=room, member_id=member_id)
                .first()
            )
            if not member:
                return {"error": "Member not found in this room."}

            if not member.is_captain:
                return {
                    "error": "Only your team's Captain (Main Bidder) can place bids! Use War Room voting."
                }

            team = Team.objects.select_for_update().get(id=member.team_id)

            if room.has_opening_bid and room.current_bidder_id == team.id:
                return {"error": "You already hold the highest bid!"}

            squad_count = RoomPlayer.objects.filter(
                room=room, status=RoomPlayer.STATUS_SOLD, sold_to=team
            ).count()
            if squad_count >= room.squad_limit:
                return {"error": f"Squad full ({squad_count}/{room.squad_limit})!"}

            required_bid = (
                room.current_bid + BID_INCREMENT
                if room.has_opening_bid
                else BASE_PRICE
            )
            if team.purse_remaining < required_bid:
                return {
                    "error": f"Insufficient purse! Need ₹{required_bid:.2f} Cr (have ₹{team.purse_remaining:.2f} Cr)."
                }

            # Valid bid — save & reset 11-second timer
            new_timer = now_ms() + TIMER_DURATION_MS
            room.current_bid = required_bid
            room.has_opening_bid = True
            room.current_bidder = team
            room.timer_ends_at = new_timer
            room.save(
                update_fields=[
                    "current_bid",
                    "has_opening_bid",
                    "current_bidder",
                    "timer_ends_at",
                    "updated_at",
                ]
            )

            Bid.objects.create(
                room=room,
                player=room.current_player,
                team=team,
                member=member,
                amount=required_bid,
            )

            recent_bids = []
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

            t_meta = FRANCHISE_MAP.get(team.code, {})
            return {
                "player_id": room.current_player_id,
                "current_bid": float(required_bid),
                "next_bid_amount": float(required_bid + BID_INCREMENT),
                "timer_ends_at": new_timer,
                "bidder_name": member.display_name,
                "current_bidder": {
                    "id": team.id,
                    "code": team.code,
                    "name": team.name,
                    "bidder_name": member.display_name,
                    "logo": t_meta.get("logo", ""),
                    "primary": t_meta.get("primary", "#38bdf8"),
                    "glow": t_meta.get("glow", "rgba(56,189,248,0.45)"),
                    "text_on_primary": t_meta.get("text_on_primary", "#ffffff"),
                },
                "recent_bids": recent_bids,
            }

    @database_sync_to_async
    def _save_team_vote_db(
        self, room_code: str, member_id: str, vote_type: str, max_price_raw
    ) -> dict:
        if vote_type not in (TeamVote.VOTE_BUY, TeamVote.VOTE_DROP, TeamVote.VOTE_MAX):
            return {"error": "Invalid vote option."}
        room = AuctionRoom.objects.filter(room_code=room_code).first()
        if not room or not room.current_player_id:
            return {"error": "No active player to vote on right now."}
        member = TeamMember.objects.filter(room=room, member_id=member_id).first()
        if not member:
            return {"error": "Member not found."}

        max_price = None
        if vote_type == TeamVote.VOTE_MAX:
            try:
                max_price = Decimal(str(max_price_raw)).quantize(Decimal("0.01"))
                if max_price < BASE_PRICE or max_price > Decimal("200.00"):
                    return {"error": "Enter a max price between ₹1.00 and ₹200.00 Cr."}
            except (InvalidOperation, TypeError, ValueError):
                return {"error": "Enter a valid max price in Cr."}

        TeamVote.objects.update_or_create(
            room=room,
            team_id=member.team_id,
            player_id=room.current_player_id,
            member_id=member.member_id,
            defaults={
                "voter_name": member.display_name,
                "vote_type": vote_type,
                "max_price": max_price,
            },
        )
        return {
            "player_id": room.current_player_id,
            "team_votes": compute_vote_summary(
                room.id, member.team_id, room.current_player_id
            ),
        }

    @database_sync_to_async
    def _create_chat_message_db(
        self, room_code: str, member_id: str, channel: str, text: str
    ) -> dict | None:
        room = AuctionRoom.objects.filter(room_code=room_code).first()
        member = (
            TeamMember.objects.select_related("team")
            .filter(room=room, member_id=member_id)
            .first()
        )
        if not room or not member:
            return None
        msg = ChatMessage.objects.create(
            room=room,
            team=member.team if channel == ChatMessage.CHANNEL_TEAM else None,
            channel=channel,
            sender_name=member.display_name,
            sender_role=member.role,
            sender_team_code=member.team.code,
            text=text,
        )
        return msg.to_dict()

    @database_sync_to_async
    def _get_pool_players_db(
        self, room_code: str, role_filter: str, search: str
    ) -> list[dict]:
        qs = RoomPlayer.objects.select_related("player").filter(
            room__room_code=room_code, status=RoomPlayer.STATUS_UNSOLD_POOL
        )
        if role_filter in ("BAT", "WK", "AR", "BOWL"):
            qs = qs.filter(player__role=role_filter)
        players = []
        for rp in qs.order_by("player__pool_rank"):
            if search and search not in rp.player.name.lower() and search not in rp.player.country.lower():
                continue
            players.append(rp.player.to_dict())
        return players

    @database_sync_to_async
    def _pass_captain_db(
        self, room_code: str, actor_member_id: str | None, target_member_id: str
    ) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.get(room_code=room_code)
            actor = TeamMember.objects.select_related("team").filter(
                room=room, member_id=actor_member_id
            ).first()
            target = TeamMember.objects.select_related("team").filter(
                room=room, member_id=target_member_id
            ).first()
            if not actor or not target:
                return {"error": "Member not found."}
            if actor.team_id != target.team_id and not actor.is_host:
                return {"error": "You can only pass Captain within your own franchise."}
            if not actor.is_captain and not actor.is_host:
                return {"error": "Only the Captain or Host can reassign Captain."}

            TeamMember.objects.filter(
                room=room, team_id=target.team_id, role=TeamMember.ROLE_CAPTAIN
            ).update(role=TeamMember.ROLE_ADVISOR)
            target.role = TeamMember.ROLE_CAPTAIN
            target.save(update_fields=["role"])
            return {
                "team_code": target.team.code,
                "new_captain_id": target.member_id,
                "new_captain_name": target.display_name,
            }

    @database_sync_to_async
    def _switch_team_db(
        self, room_code: str, member_id: str, target_team_code: str
    ) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.select_for_update().get(room_code=room_code)
            if room.status != AuctionRoom.STATUS_WAITING:
                return {"error": "Teams can only be switched before the auction starts."}

            member = TeamMember.objects.select_for_update(of=("self",)).select_related("team").filter(
                room=room, member_id=member_id
            ).first()
            if not member:
                return {"error": "Member not found in this room."}

            target_team = Team.objects.select_for_update().filter(
                room=room, code=target_team_code
            ).first()
            if not target_team:
                return {"error": f"Franchise '{target_team_code}' is not in this room."}

            if member.team_id == target_team.id:
                return {"unchanged": True}

            old_team = member.team
            was_captain = member.role == TeamMember.ROLE_CAPTAIN

            # Assign role on new team: Captain if empty, otherwise Co-Owner (Advisor)
            target_has_captain = TeamMember.objects.filter(
                room=room, team=target_team, role=TeamMember.ROLE_CAPTAIN
            ).exists()
            new_role = (
                TeamMember.ROLE_ADVISOR
                if target_has_captain
                else TeamMember.ROLE_CAPTAIN
            )

            member.team = target_team
            member.role = new_role
            member.save(update_fields=["team", "role"])

            # If multiple members now share the new team, mark it as SQUAD (War Room)
            if TeamMember.objects.filter(room=room, team=target_team).count() > 1:
                if target_team.mode != "SQUAD":
                    target_team.mode = "SQUAD"
                    target_team.save(update_fields=["mode"])

            # Ensure the old team isn't left without a Captain if teammates remain
            if was_captain:
                replacement = (
                    TeamMember.objects.filter(room=room, team=old_team)
                    .order_by("created_at")
                    .first()
                )
                if replacement:
                    replacement.role = TeamMember.ROLE_CAPTAIN
                    replacement.save(update_fields=["role"])

            return {
                "display_name": member.display_name,
                "old_team_code": old_team.code,
                "new_team_id": target_team.id,
                "new_team_code": target_team.code,
                "new_role": new_role,
            }

    @database_sync_to_async
    def _pause_auction_db(self, room_code: str, member_id: str | None) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.select_for_update().get(room_code=room_code)
            if room.host_member_id != member_id:
                return {"error": "Only the Host can pause the auction."}
            if room.status != AuctionRoom.STATUS_LIVE:
                return {"error": "Auction is not currently live."}
            if room.is_paused:
                return {"paused_remaining_ms": room.paused_remaining_ms}

            rem_ms = None
            if room.current_player_id and room.timer_ends_at:
                rem_ms = max(0, room.timer_ends_at - now_ms())

            room.is_paused = True
            room.paused_remaining_ms = rem_ms
            room.save(update_fields=["is_paused", "paused_remaining_ms", "updated_at"])
            return {"paused_remaining_ms": rem_ms}

    @database_sync_to_async
    def _resume_auction_db(self, room_code: str, member_id: str | None) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.select_for_update().get(room_code=room_code)
            if room.host_member_id != member_id:
                return {"error": "Only the Host can resume the auction."}
            if room.status != AuctionRoom.STATUS_LIVE:
                return {"error": "Auction is not currently live."}
            if not room.is_paused:
                return {
                    "player_id": room.current_player_id,
                    "timer_ends_at": room.timer_ends_at,
                }

            new_timer = None
            if room.current_player_id:
                rem = room.paused_remaining_ms
                if rem is None:
                    rem = TIMER_DURATION_MS
                new_timer = now_ms() + max(300, int(rem))

            room.is_paused = False
            room.paused_remaining_ms = None
            room.timer_ends_at = new_timer
            room.save(
                update_fields=[
                    "is_paused",
                    "paused_remaining_ms",
                    "timer_ends_at",
                    "updated_at",
                ]
            )
            return {
                "player_id": room.current_player_id,
                "timer_ends_at": new_timer,
            }

    @database_sync_to_async
    def _end_auction_db(self, room_code: str, member_id: str | None) -> dict:
        with transaction.atomic():
            room = AuctionRoom.objects.select_for_update().get(room_code=room_code)
            if room.host_member_id != member_id:
                return {"error": "Only the Host can end the auction."}
            room.status = AuctionRoom.STATUS_FINISHED
            room.current_player = None
            room.current_bidder = None
            room.timer_ends_at = None
            room.save()

            sys_msg = ChatMessage.objects.create(
                room=room,
                channel=ChatMessage.CHANNEL_SYSTEM,
                sender_name="Auctioneer",
                text="AUCTION CONCLUDED! Final squad rankings and awards are now live.",
                meta={"kind": "INFO"},
            )
            teams = list(room.teams.order_by("draft_order", "code"))
            members = list(room.members.all())
            rps = list(
                RoomPlayer.objects.filter(room=room, status=RoomPlayer.STATUS_SOLD)
                .select_related("player", "sold_to")
            )
            sold_by_team: dict[int, list[RoomPlayer]] = {t.id: [] for t in teams}
            members_by_team: dict[int, list[TeamMember]] = {t.id: [] for t in teams}
            for rp in rps:
                if rp.sold_to_id:
                    sold_by_team.setdefault(rp.sold_to_id, []).append(rp)
            for m in members:
                members_by_team.setdefault(m.team_id, []).append(m)
            teams_data = [
                serialize_team(t, sold_by_team.get(t.id, []), members_by_team.get(t.id, []))
                for t in teams
            ]
            return {
                "results": score_room_results(teams_data, room.squad_limit),
                "system_message": sys_msg.to_dict(),
            }

