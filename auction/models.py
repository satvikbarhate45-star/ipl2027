import random
import string
import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from .constants import (
    BASE_PRICE,
    DEFAULT_PURSE,
    FRANCHISE_MAP,
    ROLE_CHOICES,
    ROLE_META,
    SQUAD_LIMIT,
)


def generate_room_code() -> str:
    """Generate a unique human-friendly room code like IPL-402."""
    for _ in range(50):
        digits = "".join(random.choices(string.digits, k=3))
        code = f"IPL-{digits}"
        if not AuctionRoom.objects.filter(room_code=code).exists():
            return code
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"IPL-{suffix}"


class Player(models.Model):
    """Master catalog of IPL 2027 players across all 4 roles."""

    name = models.CharField(max_length=100, unique=True)
    role = models.CharField(max_length=8, choices=ROLE_CHOICES)
    country = models.CharField(max_length=40, default="India")
    is_overseas = models.BooleanField(default=False)
    previous_team = models.CharField(max_length=8, blank=True, default="")
    star_rating = models.PositiveSmallIntegerField(
        default=75,
        help_text="Overall T20 quality rating from 60 to 99",
    )
    batting_rating = models.PositiveSmallIntegerField(default=50)
    bowling_rating = models.PositiveSmallIntegerField(default=50)
    base_price = models.DecimalField(
        max_digits=6, decimal_places=2, default=BASE_PRICE
    )
    projected_value = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("5.00"),
        help_text="Expected market value in Cr (used for Value-for-Money scoring)",
    )
    image_url = models.URLField(max_length=500, blank=True, default="")
    stats_summary = models.CharField(max_length=160, blank=True, default="")
    pool_rank = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["pool_rank", "-star_rating", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.role}, ★{self.star_rating})"

    @property
    def default_avatar(self) -> str:
        return ROLE_META.get(self.role, ROLE_META["BAT"])["avatar"]

    @property
    def role_color(self) -> str:
        return ROLE_META.get(self.role, ROLE_META["BAT"])["color"]

    @property
    def role_short(self) -> str:
        return ROLE_META.get(self.role, ROLE_META["BAT"])["short"]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "role_short": self.role_short,
            "role_color": self.role_color,
            "country": self.country,
            "is_overseas": self.is_overseas,
            "previous_team": self.previous_team,
            "star_rating": self.star_rating,
            "batting_rating": self.batting_rating,
            "bowling_rating": self.bowling_rating,
            "base_price": float(self.base_price),
            "projected_value": float(self.projected_value),
            "image_url": self.image_url,
            "default_avatar": self.default_avatar,
            "stats_summary": self.stats_summary,
            "pool_rank": self.pool_rank,
        }


class AuctionRoom(models.Model):
    STATUS_WAITING = "WAITING"
    STATUS_LIVE = "LIVE"
    STATUS_FINISHED = "FINISHED"
    STATUS_CHOICES = [
        (STATUS_WAITING, "Waiting in Lobby"),
        (STATUS_LIVE, "Auction Live"),
        (STATUS_FINISHED, "Finished"),
    ]

    room_code = models.CharField(max_length=16, unique=True, db_index=True)
    host_member_id = models.CharField(max_length=64, blank=True, default="")
    starting_purse = models.DecimalField(
        max_digits=6, decimal_places=2, default=DEFAULT_PURSE
    )
    squad_limit = models.PositiveSmallIntegerField(default=SQUAD_LIMIT)
    status = models.CharField(
        max_length=12, choices=STATUS_CHOICES, default=STATUS_WAITING
    )
    nomination_mode = models.CharField(max_length=12, default="HOST")  # HOST / RANDOM
    turn_team = models.ForeignKey(
        "Team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="turn_rooms",
    )
    current_player = models.ForeignKey(
        Player,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="active_in_rooms",
    )
    current_bid = models.DecimalField(
        max_digits=6, decimal_places=2, default=BASE_PRICE
    )
    has_opening_bid = models.BooleanField(default=False)
    current_bidder = models.ForeignKey(
        "Team",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="leading_in_rooms",
    )
    timer_ends_at = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Server epoch milliseconds when current 11s countdown expires",
    )
    is_paused = models.BooleanField(default=False)
    paused_remaining_ms = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Frozen remaining milliseconds while auction is paused by host",
    )
    round_number = models.PositiveIntegerField(default=0)
    last_result_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Room {self.room_code} ({self.status})"


class Team(models.Model):
    room = models.ForeignKey(
        AuctionRoom, on_delete=models.CASCADE, related_name="teams"
    )
    code = models.CharField(max_length=8)
    name = models.CharField(max_length=60)
    starting_purse = models.DecimalField(
        max_digits=6, decimal_places=2, default=DEFAULT_PURSE
    )
    purse_remaining = models.DecimalField(
        max_digits=6, decimal_places=2, default=DEFAULT_PURSE
    )
    mode = models.CharField(max_length=10, default="SOLO")  # SOLO / SQUAD
    draft_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        unique_together = ("room", "code")
        ordering = ["draft_order", "code"]

    def __str__(self) -> str:
        return f"{self.code} @ {self.room.room_code}"

    @property
    def meta(self) -> dict:
        return FRANCHISE_MAP.get(self.code, {})

    @property
    def spent_purse(self) -> Decimal:
        return max(Decimal("0.00"), self.starting_purse - self.purse_remaining)


class TeamMember(models.Model):
    """Represents a connected participant/device inside a franchise war room."""

    ROLE_CAPTAIN = "CAPTAIN"
    ROLE_ADVISOR = "ADVISOR"
    ROLE_CHOICES = [
        (ROLE_CAPTAIN, "Captain (Main Bidder)"),
        (ROLE_ADVISOR, "Advisor (Co-Owner)"),
    ]

    room = models.ForeignKey(
        AuctionRoom, on_delete=models.CASCADE, related_name="members"
    )
    team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="members"
    )
    member_id = models.CharField(max_length=64, unique=True, default=uuid.uuid4)
    display_name = models.CharField(max_length=40)
    role = models.CharField(
        max_length=10, choices=ROLE_CHOICES, default=ROLE_CAPTAIN
    )
    is_host = models.BooleanField(default=False)
    is_online = models.BooleanField(default=False)
    last_seen = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["role", "created_at"]

    def __str__(self) -> str:
        return f"{self.display_name} ({self.team.code} {self.role})"

    @property
    def is_captain(self) -> bool:
        return self.role == self.ROLE_CAPTAIN


class RoomPlayer(models.Model):
    """Tracks each selected player's status inside a specific AuctionRoom."""

    STATUS_UNSOLD_POOL = "POOL"
    STATUS_LIVE = "LIVE"
    STATUS_SOLD = "SOLD"
    STATUS_UNSOLD = "UNSOLD"
    STATUS_CHOICES = [
        (STATUS_UNSOLD_POOL, "In Pool"),
        (STATUS_LIVE, "On Block"),
        (STATUS_SOLD, "Sold"),
        (STATUS_UNSOLD, "Unsold"),
    ]

    room = models.ForeignKey(
        AuctionRoom, on_delete=models.CASCADE, related_name="room_players"
    )
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="room_entries"
    )
    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default=STATUS_UNSOLD_POOL
    )
    sold_to = models.ForeignKey(
        Team,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="acquired_players",
    )
    sold_price = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    sold_order = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("room", "player")
        ordering = ["player__pool_rank", "player__name"]

    def __str__(self) -> str:
        return f"{self.player.name} [{self.status}] in {self.room.room_code}"


class Bid(models.Model):
    room = models.ForeignKey(
        AuctionRoom, on_delete=models.CASCADE, related_name="bids"
    )
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="bids"
    )
    team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="bids"
    )
    member = models.ForeignKey(
        TeamMember,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bids",
    )
    amount = models.DecimalField(max_digits=6, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.team.code} ₹{self.amount} Cr on {self.player.name}"


class ChatMessage(models.Model):
    CHANNEL_GLOBAL = "GLOBAL"
    CHANNEL_TEAM = "TEAM"
    CHANNEL_SYSTEM = "SYSTEM"
    CHANNEL_CHOICES = [
        (CHANNEL_GLOBAL, "Global Room"),
        (CHANNEL_TEAM, "Team War Room"),
        (CHANNEL_SYSTEM, "System Alert"),
    ]

    room = models.ForeignKey(
        AuctionRoom, on_delete=models.CASCADE, related_name="messages"
    )
    team = models.ForeignKey(
        Team,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="chat_messages",
        help_text="Set for TEAM private messages or winning team on SYSTEM cards",
    )
    channel = models.CharField(
        max_length=10, choices=CHANNEL_CHOICES, default=CHANNEL_GLOBAL
    )
    sender_name = models.CharField(max_length=40, default="Auctioneer")
    sender_role = models.CharField(max_length=16, blank=True, default="")
    sender_team_code = models.CharField(max_length=8, blank=True, default="")
    text = models.TextField(max_length=500)
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"[{self.channel}] {self.sender_name}: {self.text[:40]}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "channel": self.channel,
            "team_id": self.team_id if self.channel == self.CHANNEL_TEAM else None,
            "team_code": self.sender_team_code,
            "sender_name": self.sender_name,
            "sender_role": self.sender_role,
            "text": self.text,
            "meta": self.meta or {},
            "timestamp": int(self.created_at.timestamp() * 1000),
            "time_str": timezone.localtime(self.created_at).strftime("%H:%M"),
        }


class TeamVote(models.Model):
    """War room quick-tap vote pill (BUY / DROP / MAX) for the active player."""

    VOTE_BUY = "BUY"
    VOTE_DROP = "DROP"
    VOTE_MAX = "MAX"
    VOTE_CHOICES = [
        (VOTE_BUY, "BUY"),
        (VOTE_DROP, "DROP"),
        (VOTE_MAX, "MAX"),
    ]

    room = models.ForeignKey(
        AuctionRoom, on_delete=models.CASCADE, related_name="votes"
    )
    team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="votes"
    )
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="team_votes"
    )
    member_id = models.CharField(max_length=64)
    voter_name = models.CharField(max_length=40)
    vote_type = models.CharField(max_length=8, choices=VOTE_CHOICES)
    max_price = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("room", "team", "player", "member_id")

