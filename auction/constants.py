"""
IPL 2027 Auction Game constants, franchise metadata, color palettes, and rules.
"""
from decimal import Decimal

# Core Auction Rules
MIN_TEAMS = 2
MAX_TEAMS = 10
MAX_PLAYERS_PER_TEAM = 15
SQUAD_LIMIT = MAX_PLAYERS_PER_TEAM
MIN_POOL_SIZE = MIN_TEAMS * MAX_PLAYERS_PER_TEAM  # 30 (minimum for 2 teams x 15)
MAX_POOL_SIZE = None  # Dynamic: draws from all available players in DB (no hardcoded 100 cap)
DEFAULT_PURSE = Decimal("120.00")
BASE_PRICE = Decimal("1.00")
BID_INCREMENT = Decimal("0.25")
TIMER_DURATION_MS = 11000  # 11 seconds

# Role Definitions
ROLE_CHOICES = [
    ("BAT", "Batter"),
    ("WK", "Wicketkeeper"),
    ("AR", "All-Rounder"),
    ("BOWL", "Bowler"),
]

ROLE_META = {
    "BAT": {"label": "Batters", "short": "Bat", "color": "#38bdf8", "avatar": "images/avatars/bat.svg"},
    "WK": {"label": "Wicketkeepers", "short": "WK", "color": "#fbbf24", "avatar": "images/avatars/wk.svg"},
    "AR": {"label": "All-Rounders", "short": "AR", "color": "#a855f7", "avatar": "images/avatars/ar.svg"},
    "BOWL": {"label": "Bowlers", "short": "Bowl", "color": "#10b981", "avatar": "images/avatars/bowl.svg"},
}

# Ideal squad role targets for 15-player squad (used by Scoring & Needs Assistant)
IDEAL_ROLE_TARGETS = {
    "BAT": {"min": 4, "ideal": 5, "max": 6},
    "WK": {"min": 2, "ideal": 2, "max": 3},
    "AR": {"min": 3, "ideal": 4, "max": 5},
    "BOWL": {"min": 4, "ideal": 4, "max": 6},
}

# 10 IPL Franchises with Exact Dynamic Color Palettes
FRANCHISES = [
    {
        "code": "CSK",
        "name": "Chennai Super Kings",
        "short_name": "Super Kings",
        "city": "Chennai",
        "primary": "#F9CD05",
        "secondary": "#004BA0",
        "accent": "#FFE45E",
        "bg_tint": "rgba(249, 205, 5, 0.16)",
        "glow": "rgba(249, 205, 5, 0.45)",
        "text_on_primary": "#0B162C",
        "confetti": ["#F9CD05", "#004BA0", "#FFE45E", "#FFFFFF"],
        "logo": "images/logos/csk.svg",
        "bg": "images/bg/csk.png",
    },
    {
        "code": "MI",
        "name": "Mumbai Indians",
        "short_name": "Indians",
        "city": "Mumbai",
        "primary": "#0066CC",
        "secondary": "#D1AB3E",
        "accent": "#3898FF",
        "bg_tint": "rgba(0, 102, 204, 0.18)",
        "glow": "rgba(0, 118, 235, 0.50)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#0066CC", "#D1AB3E", "#3898FF", "#FFFFFF"],
        "logo": "images/logos/mi.svg",
        "bg": "images/bg/mi.png",
    },
    {
        "code": "RCB",
        "name": "Royal Challengers Bengaluru",
        "short_name": "Royal Challengers",
        "city": "Bengaluru",
        "primary": "#EC1C24",
        "secondary": "#D4AF37",
        "accent": "#FF4757",
        "bg_tint": "rgba(236, 28, 36, 0.17)",
        "glow": "rgba(236, 28, 36, 0.48)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#EC1C24", "#D4AF37", "#111111", "#FFFFFF"],
        "logo": "images/logos/rcb.svg",
        "bg": "images/bg/rcb.png",
    },
    {
        "code": "KKR",
        "name": "Kolkata Knight Riders",
        "short_name": "Knight Riders",
        "city": "Kolkata",
        "primary": "#7B3FE4",
        "secondary": "#F2C94C",
        "accent": "#A78BFA",
        "bg_tint": "rgba(123, 63, 228, 0.18)",
        "glow": "rgba(147, 83, 245, 0.50)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#7B3FE4", "#F2C94C", "#3A225D", "#FFFFFF"],
        "logo": "images/logos/kkr.svg",
        "bg": "images/bg/kkr.png",
    },
    {
        "code": "SRH",
        "name": "Sunrisers Hyderabad",
        "short_name": "Sunrisers",
        "city": "Hyderabad",
        "primary": "#F26522",
        "secondary": "#FF9F1C",
        "accent": "#FF8038",
        "bg_tint": "rgba(242, 101, 34, 0.18)",
        "glow": "rgba(242, 101, 34, 0.50)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#F26522", "#FF9F1C", "#1A1A1A", "#FFFFFF"],
        "logo": "images/logos/srh.svg",
        "bg": "images/bg/srh.png",
    },
    {
        "code": "RR",
        "name": "Rajasthan Royals",
        "short_name": "Royals",
        "city": "Jaipur",
        "primary": "#EA1A85",
        "secondary": "#254AA5",
        "accent": "#FF4FA9",
        "bg_tint": "rgba(234, 26, 133, 0.17)",
        "glow": "rgba(234, 26, 133, 0.48)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#EA1A85", "#254AA5", "#FF4FA9", "#FFFFFF"],
        "logo": "images/logos/rr.svg",
        "bg": "images/bg/rr.png",
    },
    {
        "code": "DC",
        "name": "Delhi Capitals",
        "short_name": "Capitals",
        "city": "New Delhi",
        "primary": "#17479E",
        "secondary": "#EF1B23",
        "accent": "#3B82F6",
        "bg_tint": "rgba(23, 71, 158, 0.22)",
        "glow": "rgba(59, 130, 246, 0.48)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#17479E", "#EF1B23", "#3B82F6", "#FFFFFF"],
        "logo": "images/logos/dc.svg",
        "bg": "images/bg/dc.png",
    },
    {
        "code": "PBKS",
        "name": "Punjab Kings",
        "short_name": "Punjab Kings",
        "city": "Chandigarh",
        "primary": "#ED1B24",
        "secondary": "#CBD5E1",
        "accent": "#F87171",
        "bg_tint": "rgba(237, 27, 36, 0.17)",
        "glow": "rgba(237, 27, 36, 0.46)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#ED1B24", "#CBD5E1", "#94A3B8", "#FFFFFF"],
        "logo": "images/logos/pbks.svg",
        "bg": "images/bg/pbks.png",
    },
    {
        "code": "GT",
        "name": "Gujarat Titans",
        "short_name": "Titans",
        "city": "Ahmedabad",
        "primary": "#2B4C7E",
        "secondary": "#DBB454",
        "accent": "#5A86C5",
        "bg_tint": "rgba(219, 180, 84, 0.15)",
        "glow": "rgba(219, 180, 84, 0.42)",
        "text_on_primary": "#FFFFFF",
        "confetti": ["#1B2133", "#DBB454", "#5A86C5", "#FFFFFF"],
        "logo": "images/logos/gt.svg",
        "bg": "images/bg/gt.png",
    },
    {
        "code": "LSG",
        "name": "Lucknow Super Giants",
        "short_name": "Super Giants",
        "city": "Lucknow",
        "primary": "#00AEEF",
        "secondary": "#F58220",
        "accent": "#38D1FF",
        "bg_tint": "rgba(0, 174, 239, 0.17)",
        "glow": "rgba(0, 174, 239, 0.48)",
        "text_on_primary": "#05192D",
        "confetti": ["#00AEEF", "#F58220", "#0A2A66", "#FFFFFF"],
        "logo": "images/logos/lsg.svg",
        "bg": "images/bg/lsg.png",
    },
]

FRANCHISE_MAP = {f["code"]: f for f in FRANCHISES}
FRANCHISE_CODES = [f["code"] for f in FRANCHISES]

