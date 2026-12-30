# IPL 2027 Auction Game 🏏

Real-time, multi-device **IPL 2027 Player Auction Game** built with **Django**, **Django Channels (WebSockets)**, **Daphne**, **WhiteNoise**, and **SQLite / PostgreSQL** — ready for one-click deployment on **Render**.

## Key Features
- **Instant WebSockets (Zero Refreshes):** Bids, nominations, timer resets, purse bars, squad trackers, War Room votes, and dual chat push live across all connected devices.
- **Timestamp-Based 11s Timer:** Server sends `timer_ends_at` (epoch ms + `11000` ms) with `server_now` clock-skew compensation — no per-second tick spam.
- **Reconnect Safety:** Session (`room_code`, `team_id`, `member_id`, `role`) is saved in `localStorage`. On refresh or brief drops, a `"Reconnecting..."` badge appears, bidding pauses, and a full `STATE_SNAPSHOT` resyncs immediately.
- **Create & Join Flow:** Choose 2–10 franchises, configurable starting purse (default ₹120 Cr), and 70–100 players (`Select Top 75`, role filters `All | Bat | WK | AR | Bowl`). Join **Solo** or as a **Duo / Squad (War Room)** (Captain bids, Advisors chat & vote).
- **Dynamic Franchise Themes & Assets:** Custom dark stadium arena backgrounds (`static/images/bg/<team>.png`), bespoke vector crest emblems (`static/images/logos/<team>.svg`), role-coded jersey avatars (`static/images/avatars/`), auction stage hero banner, and golden winner trophy graphic (`static/images/banners/`).
- **Dual WhatsApp-Style Chat:** Strictly private **Team War Room** tab (isolated Channels group per franchise) with **`BUY` / `DROP` / `MAX ₹X Cr`** live vote pills + **"Suggest Needs" Assistant**, plus **Global Room** tab with formatted SOLD/UNSOLD/NOMINATE alert cards.
- **Final Results & Leaderboard:** Scores every squad out of **100** (Balance `/35`, Value-for-Money `/30`, Star Power `/35`), highlights `#1 Best Team`, `Most Expensive Buy`, `Best Value Buy`, and `Star Signing`.

## Local Setup & Run

```bash
pip install -r requirements.txt
python manage.py makemigrations auction
python manage.py migrate
python manage.py seed_players
daphne -b 127.0.0.1 -p 8000 ipl_auction.asgi:application
```

Open `http://127.0.0.1:8000/` in two or more browser tabs/windows to test multiplayer bidding and War Room chat!

## Deploy on Render

### Option A: Blueprint (`render.yaml`)
Push this repo to GitHub and click **New → Blueprint** on Render. `render.yaml` automatically configures the web service, PostgreSQL database, build script, and Daphne start command.

### Option B: Manual Web Service
1. **Runtime:** `Python 3`
2. **Build Command:**
   ```bash
   chmod +x build.sh && ./build.sh
   ```
   *(Or run directly: `pip install -r requirements.txt && python manage.py collectstatic --no-input && python manage.py migrate --no-input && python manage.py seed_players`)*
3. **Start Command:**
   ```bash
   daphne -b 0.0.0.0 -p $PORT ipl_auction.asgi:application
   ```
4. **Environment Variables:**
   | Key | Value |
   | --- | --- |
   | `SECRET_KEY` | Strong random string |
   | `DEBUG` | `False` |
   | `ALLOWED_HOSTS` | `.onrender.com` |
   | `CSRF_TRUSTED_ORIGINS` | `https://your-service-name.onrender.com` |
   | `DATABASE_URL` | *(Optional)* Render PostgreSQL Internal URL (defaults to SQLite if omitted) |
   | `REDIS_URL` | *(Optional)* Redis URL to switch from `InMemoryChannelLayer` to `RedisChannelLayer` for multi-instance scaling |

5. **Health Check Path:** `/health/`

