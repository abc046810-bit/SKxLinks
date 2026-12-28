# SKxLinks — Professional File to Link Bot

File upload → shareable link + **permanent custom-domain links** + multi Mongo + force-join leave DM + online/offline alerts.

## Permanent links (custom domain)

Example permanent link:
```text
https://files.yourdomain.com/AbC123XyZ
```

User opens page → professional dark card (SK Cinema style) → **Open in Telegram** button → files milti hain.

Bot badalne pe sirf Cloudflare Worker mein `BOT_USERNAME` change karo — **purane permanent links alive rehte hain**.

### Cloudflare setup (ek baar)

1. Cloudflare Dashboard → **Workers & Pages** → Create Worker  
2. Code paste karo: `cloudflare/permanent_link_worker.js` → Deploy  
3. **Settings → Variables**:
   | Variable | Example |
   |----------|---------|
   | `BOT_USERNAME` | `SKxLinksBot` |
   | `API_BASE` | `https://your-app.onrender.com` |
   | `OWNER_USERNAME` | `SunilChoudhary08` |
   | `BRAND_NAME` | `SKxLinks` |
   | `AUTO_REDIRECT_SEC` | `0` (or `3` for auto-open) |
4. **Triggers → Custom Domains** → `files.yourdomain.com` add karo  
   (ya workers.dev URL use karo free)  
5. Bot Render env mein set karo:
   ```text
   PUBLIC_DOMAIN=https://files.yourdomain.com
   ```

Ab management panel mein **Telegram link + Permanent link** dono dikhenge.

### Offline monitor (optional, recommended)

`cloudflare/offline_monitor_worker.js` — alag Worker + Cron `*/5 * * * *`  
Variables: `HEALTH_URL`, `BOT_TOKEN`, `ALERT_CHATS` + KV `MONITOR_KV`

## Multi MongoDB
```
MONGO_URI=...
MONGO_URI_2=...
MONGO_URI_3=...
```

## Force join + leave DM
Bot ko force channels mein **Admin** banao.  
Leave pe turant DM: *Dude, why you left...*

## Env (Render)

| Key | Required | Notes |
|-----|----------|-------|
| BOT_TOKEN | Yes | |
| BOT_USERNAME | Yes | |
| OWNER_ID | Yes | |
| OWNER_USERNAME | No | default SunilChoudhary08 |
| MONGO_URI / MONGO_URI_1 | Yes | |
| MONGO_URI_2… | No | |
| PORT | Yes | 8080 |
| LOG_CHANNEL | Yes | One shared channel for status messages, permanent file storage, and generated-link posts; Bot must be ADMIN |
| STORAGE_CHANNEL | Not needed | `LOG_CHANNEL` is automatically used for storage too. Old `STORAGE_CHANNEL` is accepted only as a fallback if `LOG_CHANNEL` is empty. |
| PUBLIC_DOMAIN | No | permanent short links |
| DELETE_AFTER_SEC | No | default 120 |

## Deploy
1. Upload to GitHub  
2. Render Web Service → `python bot.py`  
3. Cloudflare Worker for permanent links  
4. (Optional) offline monitor Worker  

## Commands
/start /new /mylinks /stats /help /cancel  
Owner: /broadcast /addadmin /removeadmin


## Permanent Storage Channel (important)

1. Create ONE Telegram channel for both logs and permanent storage.
2. Add the Bot as an **ADMIN** with permission to post messages.
3. Add Render environment variable `LOG_CHANNEL` with the numeric channel ID (usually starts with `-100`). Do not create a separate Storage Channel variable.
4. When the admin presses **Done — Generate Link**, all files are copied into this channel first. MongoDB stores their channel/message IDs. Immediately after the files, the bot posts ONE bundle summary containing the permanent link (and Telegram link when available) plus the file names.
5. The same channel also receives status notifications. Keep using this channel when changing Bot username/token; add the replacement Bot as an ADMIN before switching traffic.

### Migrate links created before this update

Before replacing the old Bot token, deploy this updated code with the **old/current token** and correct `LOG_CHANNEL` (the shared channel), add the Bot as channel ADMIN, then send `/migrate_storage` to the Bot as Owner. It migrates existing MongoDB file records into the Storage Channel and saves their channel/message references. Wait for the report to show `Failed: 0` before changing the Bot token. If a legacy file ID is already invalid for the current Bot, it cannot be migrated through that Bot; the original file must be uploaded to the Storage Channel again.

New links are stored directly in the Storage Channel. The bot still requires the same MongoDB data for permanent link codes and metadata.
