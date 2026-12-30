from django.urls import path
from . import views

app_name = "auction"

urlpatterns = [
    path("", views.lobby_view, name="lobby"),
    path("room/<str:room_code>/", views.room_view, name="room"),
    path("health/", views.health_check, name="health"),
    path("api/players/", views.api_players, name="api_players"),
    path("api/room/<str:room_code>/info/", views.api_room_info, name="api_room_info"),
    path("api/create-room/", views.api_create_room, name="api_create_room"),
    path("api/join-room/", views.api_join_room, name="api_join_room"),
]

