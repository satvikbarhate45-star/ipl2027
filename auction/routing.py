from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r"^ws/auction/(?P<room_code>[A-Za-z0-9\-]+)/$", consumers.AuctionConsumer.as_asgi()),
]

