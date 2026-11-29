# SKxLinksBot (@SKxLinksBot)

Professional Telegram bot for sharing movies, shows & video packs with force-join, deep links, rich posts, auto-delete, and **advanced link management panel**.

## Features

### Core
- Admin creates posts (step-by-step + bulk paste)
- **Video Pack** (`/videos`) — forward multiple videos → one share link
- Share deep link: `https://t.me/SKxLinksBot?start=CODE`
- Users must join required channels (checked **every time**)
- Full rich message delivery + **configurable auto-delete**
- Multi MongoDB URI support (old posts stay on old cluster)

### New Advanced Link Management (from your screenshots)
After creating a share link you get a full control panel:

| Button | What it does |
|--------|--------------|
| 📤 Share / 📋 Copy link | Get the deep link again |
| 📊 Stats | Opens count + unique people |
| 📁 Files | List all files in the pack |
| ⏸ Pause / ▶️ Resume | Temporarily disable the link |
| 🗑 Delete | Permanently remove link |
| ⚙️ Settings | Language, Expires, People, Password, Auto-delete, Re-send, No saving/sharing, Reset |

- Per-link **auto-delete** time (1 / 2 / 5 / 10 min)
- Pause / Resume links
- Open & unique viewer stats
- Password toggle (basic)
- Owner gets **🟢 Bot is Online** message on every start / after Render suspend recovery

## Force-join channels
- https://t.me/The_Sk08 (`@The_Sk08`)
- https://t.me/Movielink_08 (`@Movielink_08`)

**Important:** Add this bot as **Admin** in both channels (so it can check membership).

## Render deploy (Free Web Service)

1. Push this folder to GitHub
2. Render → New → Web Service
3. **Environment variables:**

| Key | Value |
|-----|--------|
| `BOT_TOKEN` | from @BotFather for @SKxLinksBot |
| `BOT_USERNAME` | `SKxLinksBot` |
| `OWNER_ID` | `8723278238` |
| `MONGO_URI` | your Atlas URI (or `MONGO_URI_1`) |
| `MONGO_URI_2` | optional second cluster |
| `MONGO_URI_3` | optional third |
| `PORT` | `8080` |

4. Start command: `python bot.py`
5. **UptimeRobot** (or similar) → HTTP monitor on `https://your-app.onrender.com/health` every 5 minutes  
   → This keeps free tier awake and prevents long suspends.

### What happens on suspend / restart
- When Render free service sleeps or suspends and later wakes up, the bot sends you a message:  
  **🟢 SKxLinksBot is Online**  
  so you know it recovered.

## MongoDB Atlas
1. Create free cluster
2. Database Access → user + password
3. Network Access → `0.0.0.0/0`
4. Connect → Drivers → copy URI  
   Example: `mongodb+srv://user:pass@cluster0.xxx.mongodb.net/?retryWrites=true&w=majority`  
   (db name `skxlinks` is applied automatically)

When first cluster is full, create another and set `MONGO_URI_2`.  
**New posts** go to the first writable URI.  
**Old share links** still load from the URI where they were saved.

## Admin usage
- `/new` or send poster photo → create post
- `/bulk` → poster + paste caption
- `/videos` → forward 1 or many videos → Get Share Link → **Management Panel**
- Confirm options:
  1. Send to Me
  2. Send to Channel (`/setchannel @Channel`)
  3. **Get Share Link** → management panel appears

## User flow
1. Open share link
2. Join both channels
3. Tap **I Joined — Check Again**
4. Receive full post / all videos
5. Forward/save — **deleted after configured time** (default 2 min)

Leaving a channel removes access until they rejoin (re-checked every time).

## Commands menu
Set automatically on start: start, new, bulk, videos, cancel, setchannel, getchannel, broadcast, help
