from django.contrib import admin
from .models import (
    AuctionRoom,
    Bid,
    ChatMessage,
    Player,
    RoomPlayer,
    Team,
    TeamMember,
    TeamVote,
)


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("pool_rank", "name", "role", "country", "star_rating", "projected_value", "previous_team")
    list_filter = ("role", "is_overseas", "previous_team")
    search_fields = ("name", "country")
    ordering = ("pool_rank",)


@admin.register(AuctionRoom)
class AuctionRoomAdmin(admin.ModelAdmin):
    list_display = ("room_code", "status", "starting_purse", "round_number", "current_player", "current_bid", "created_at")
    list_filter = ("status",)
    search_fields = ("room_code",)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("code", "room", "purse_remaining", "starting_purse", "mode")
    list_filter = ("code", "mode")


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("display_name", "team", "role", "is_host", "is_online")
    list_filter = ("role", "is_host", "is_online")


admin.site.register(RoomPlayer)
admin.site.register(Bid)
admin.site.register(ChatMessage)
admin.site.register(TeamVote)

