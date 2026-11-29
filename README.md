# SKxLinks — Clean File to Link Bot

Professional Telegram bot: **Upload files → Get shareable link → Manage it**

## Features

- Upload 1 or many files (video, document, photo, audio)
- One deep link for all files
- When user opens link → receives all files
- **Professional Management Panel**:
  - Share / Copy Link
  - Stats (opens + unique people)
  - Files list
  - Rename
  - Pause / Resume
  - Delete
  - Settings (Auto-delete time, Password, No saving, Reset)
- Force-join channels (optional)
- Auto-delete after configurable time
- Owner gets online notification on start/restart
- Render free tier ready + `/health` endpoint

## Deploy on Render (Free)

1. Upload this folder to GitHub
2. Render → New → Web Service
3. Environment Variables:

| Key | Value |
|-----|-------|
| `BOT_TOKEN` | From @BotFather |
| `BOT_USERNAME` | YourBotUsername |
| `OWNER_ID` | Your Telegram user ID |
| `MONGO_URI` | MongoDB Atlas connection string |
| `PORT` | `8080` |

4. Start Command: `python bot.py`
5. Add UptimeRobot monitor on `https://your-app.onrender.com/health` every 5 minutes

## How to use (Admin)

1. Send `/new` or just send files
2. Send all files you want
3. Tap **Done — Generate Link**
4. You get the link + Management Panel
5. Use `/mylinks` to see recent links

## User flow

1. Open the share link
2. Join required channels (if any)
3. Receive all files
4. Files auto-delete after set time (default 2 min)

## Commands

- `/start` — Start
- `/new` — Start collecting files
- `/mylinks` — Your recent links
- `/help` — Help
- `/cancel` — Cancel current action
