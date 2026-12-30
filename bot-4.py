"""
SKxLinks - Professional File to Link Bot
- Multi MongoDB (auto failover when one is full)
- Force-join channels + instant leave detection + DM
- Clean management panel
- Online notify (owner + log channel)
- Broadcast, admins, mylinks
Render Free Web Service ready
"""

import os
import re
import json
import time
import signal
import logging
import asyncio
import secrets
import string
from datetime import datetime, timezone, timedelta
from threading import Thread
from flask import Flask
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from telegram import (
    Update,
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ChatMemberUpdated,
    ChatMember,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ParseMode, ChatMemberStatus

# ================== CONFIG ==================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
OWNER_ID = int(os.environ.get("OWNER_ID", "8723278238"))
BOT_USERNAME = os.environ.get("BOT_USERNAME", "SKxLinksBot")
PORT = int(os.environ.get("PORT", 8080))
DELETE_AFTER_SEC = int(os.environ.get("DELETE_AFTER_SEC", "120"))
# One shared channel is used for BOTH status logs and permanent file storage.
# Set LOG_CHANNEL to the channel's numeric ID (usually -100...).
# STORAGE_CHANNEL remains supported as a backward-compatible fallback only.
_shared_channel = (os.environ.get("LOG_CHANNEL") or os.environ.get("STORAGE_CHANNEL") or "").strip()
if _shared_channel and _shared_channel.lstrip("-").isdigit():
    _shared_channel = int(_shared_channel)
LOG_CHANNEL = _shared_channel
STORAGE_CHANNEL = _shared_channel
# Permanent short domain (Cloudflare Worker) e.g. https://files.yourdomain.com
PUBLIC_DOMAIN = (os.environ.get("PUBLIC_DOMAIN") or os.environ.get("SHORT_DOMAIN") or "").rstrip("/")
OWNER_USERNAME = (os.environ.get("OWNER_USERNAME") or "SunilChoudhary08").lstrip("@")

# Force-join channels. Bot must be ADMIN in these channels.
# You can also set FORCE_CHANNELS_JSON env as JSON list of dicts.
FORCE_CHANNELS = [
    {"username": "The_Sk08", "url": "https://t.me/The_Sk08", "title": "THE SK08", "chat_id": None},
    {"username": "Movielink_08", "url": "https://t.me/Movielink_08", "title": "MOVIE LINKS", "chat_id": None},
]

# Optional: override from env
_fc_json = os.environ.get("FORCE_CHANNELS_JSON")
if _fc_json:
    try:
        FORCE_CHANNELS = json.loads(_fc_json)
    except Exception:
        pass

# Runtime force channels (owner can edit via bot; persisted in Mongo)
_force_channels_runtime = None  # list or None = use FORCE_CHANNELS default


def get_force_channels():
    global _force_channels_runtime
    if _force_channels_runtime is not None:
        return _force_channels_runtime
    return FORCE_CHANNELS


def set_force_channels(channels: list):
    global _force_channels_runtime
    _force_channels_runtime = list(channels)
    if not _mongo_clients:
        return
    for _, _, db in _mongo_clients:
        try:
            db.settings.update_one(
                {"_id": "force_channels"},
                {"$set": {"channels": channels, "updated_at": datetime.now(timezone.utc).isoformat()}},
                upsert=True,
            )
            return
        except Exception as e:
            logger.warning(f"save force channels: {e}")


def load_force_channels_from_db():
    global _force_channels_runtime
    if not _mongo_clients:
        return
    for _, _, db in _mongo_clients:
        try:
            doc = db.settings.find_one({"_id": "force_channels"})
            if doc and isinstance(doc.get("channels"), list):
                _force_channels_runtime = doc["channels"]
                logger.info(f"Loaded {len(_force_channels_runtime)} force channels from DB")
                return
        except Exception as e:
            logger.warning(f"load force channels: {e}")


# ---- Premium English copy ----
MSG = {
    "welcome_user": (
        "✨ *SKxLinks*\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "📦 Your files, one clean link.\n\n"
        "🔗 Open a shared link to receive files instantly.\n"
        "🔒 Secure · ⚡ Fast · 🗑 Auto-managed"
    ),
    "welcome_admin": (
        "✦ *SKxLinks Control*\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Welcome back, *{name}*.\n\n"
        "Send files to generate a permanent share link.\n"
        "Manage access, force-join, and delivery from one panel.\n\n"
        "Choose an action below."
    ),
    "access_locked": (
        "🔒 *Access Required*\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Join the channel(s) below to unlock this link:\n"
        "→ *{names}*\n\n"
        "Then tap *I Joined — Check Again*."
    ),
    "preparing": (
        "📦 *Preparing delivery*\n\n"
        "*{n}* file(s) incoming.\n"
        "Auto-delete in *{mins} min* — save or forward now."
    ),
    "auto_del": (
        "⏱ *Auto-delete in {mins} min*\n"
        "Forward or save your files before they disappear."
    ),
    "invalid_link": "✗ This link is invalid or has been removed.",
    "paused": "⏸ This link is temporarily paused by the owner.",
}


def copy_text(key: str, **kwargs) -> str:
    s = MSG.get(key, key)
    try:
        return s.format(**kwargs)
    except Exception:
        return s

# Rate-limit leave DMs (seconds)
LEFT_DM_GAP_SEC = 30
_LEFT_DM_AT = {}  # (user_id, chat_id) -> timestamp

# Conversation states
COLLECTING_FILES, WAITING_RENAME, WAITING_PASSWORD, ADDING_FILES = range(4)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

ADMINS_FILE = "admins.json"

# ================== ADMINS ==================
def load_admins():
    if os.path.exists(ADMINS_FILE):
        try:
            with open(ADMINS_FILE, "r") as f:
                return set(json.load(f).get("admins", []))
        except Exception:
            pass
    return set()


def save_admins(admins_set):
    with open(ADMINS_FILE, "w") as f:
        json.dump({"admins": list(admins_set)}, f, indent=2)


ADMINS = load_admins()
ADMINS.add(OWNER_ID)


def is_admin(user_id: int) -> bool:
    return user_id in ADMINS or user_id == OWNER_ID


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


# ================== MULTI MONGO ==================
_mongo_clients = []  # list of (label, client, db)


def _collect_mongo_uris():
    uris = []
    single = os.environ.get("MONGO_URI") or os.environ.get("MONGODB_URI")
    if single and single.strip():
        uris.append(("URI_1", single.strip()))
    for i in range(1, 11):
        u = os.environ.get(f"MONGO_URI_{i}")
        if u and u.strip():
            label = f"URI_{i}"
            if not any(x[0] == label for x in uris):
                uris.append((label, u.strip()))
    # dedupe by value
    seen = set()
    out = []
    for label, u in uris:
        if u not in seen:
            seen.add(u)
            out.append((label, u))
    return out


def init_mongo():
    global _mongo_clients
    _mongo_clients = []
    for label, uri in _collect_mongo_uris():
        try:
            client = MongoClient(
                uri,
                serverSelectionTimeoutMS=15000,
                connectTimeoutMS=15000,
            )
            client.admin.command("ping")
            db = client["skxlinks"]
            # indexes
            try:
                db.links.create_index("code", unique=True)
                db.links.create_index("created_by")
                db.users.create_index("user_id", unique=True)
                db.joins.create_index([("user_id", 1), ("chat_id", 1)], unique=True)
            except Exception:
                pass
            _mongo_clients.append((label, client, db))
            logger.info(f"✅ Mongo connected: {label}")
        except Exception as e:
            logger.warning(f"❌ Mongo failed {label}: {e}")
    if not _mongo_clients:
        logger.error("No MongoDB connected. Set MONGO_URI or MONGO_URI_1")


def mongo_ready() -> bool:
    return len(_mongo_clients) > 0


def gen_code(n: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def track_user(user_id: int, username: str = None, first_name: str = None):
    """Best-effort user tracking for broadcast (first available cluster)."""
    if not _mongo_clients:
        return
    doc = {
        "user_id": int(user_id),
        "username": username,
        "first_name": first_name,
        "last_seen": datetime.now(timezone.utc).isoformat(),
    }
    for label, client, db in _mongo_clients:
        try:
            db.users.update_one(
                {"user_id": int(user_id)},
                {"$set": doc, "$setOnInsert": {"joined_at": doc["last_seen"]}},
                upsert=True,
            )
            return
        except Exception as e:
            logger.warning(f"track_user {label}: {e}")


def get_all_user_ids() -> list:
    ids = set()
    for label, client, db in _mongo_clients:
        try:
            for u in db.users.find({}, {"user_id": 1}):
                if u.get("user_id"):
                    ids.add(int(u["user_id"]))
        except Exception as e:
            logger.warning(f"get users {label}: {e}")
    return list(ids)


def save_link(doc: dict) -> str:
    """
    Save to FIRST writable Mongo.
    Returns code.
    """
    if not _mongo_clients:
        raise RuntimeError("MongoDB not configured. Set MONGO_URI")

    code = gen_code(10)
    for _ in range(12):
        found = False
        for _, _, db in _mongo_clients:
            try:
                if db.links.find_one({"code": code}):
                    found = True
                    break
            except Exception:
                pass
        if not found:
            break
        code = gen_code(10)

    doc = dict(doc)
    doc["code"] = code
    doc["created_at"] = datetime.now(timezone.utc).isoformat()
    doc.setdefault("opens", 0)
    doc.setdefault("unique_openers", [])
    doc.setdefault("paused", False)
    doc.setdefault("password", None)
    doc.setdefault("expires_at", None)
    doc.setdefault("max_people", None)
    doc.setdefault("auto_delete_sec", DELETE_AFTER_SEC)
    doc.setdefault("prevent_forward", False)
    doc.setdefault("title", doc.get("title") or f"Files ({len(doc.get('files', []))})")

    last_err = None
    for label, client, db in _mongo_clients:
        try:
            db.links.insert_one(doc)
            logger.info(f"Link {code} saved on {label}")
            return code
        except PyMongoError as e:
            last_err = e
            logger.warning(f"Write failed on {label}: {e}")
            continue
    raise RuntimeError(f"All Mongo URIs failed to write: {last_err}")


def get_link(code: str):
    """Search ALL clusters (old links stay on old cluster)."""
    if not code:
        return None
    code = code.strip()
    for label, client, db in _mongo_clients:
        try:
            doc = db.links.find_one({"code": code})
            if doc:
                doc.pop("_id", None)
                doc["_mongo_label"] = label
                return doc
        except Exception as e:
            logger.warning(f"Read failed {label}: {e}")
    return None


def update_link(code: str, updates: dict) -> bool:
    for label, client, db in _mongo_clients:
        try:
            res = db.links.update_one({"code": code}, {"$set": updates})
            if res.matched_count:
                return True
        except Exception as e:
            logger.warning(f"update_link {label}: {e}")
    return False


def delete_link(code: str) -> bool:
    deleted = False
    for _, _, db in _mongo_clients:
        try:
            res = db.links.delete_one({"code": code})
            if res.deleted_count:
                deleted = True
        except Exception:
            pass
    return deleted


def increment_opens(code: str, user_id: int):
    link = get_link(code)
    if not link:
        return
    opens = int(link.get("opens") or 0) + 1
    unique = list(link.get("unique_openers") or [])
    uid = int(user_id)
    if uid not in unique:
        unique.append(uid)
    update_link(code, {"opens": opens, "unique_openers": unique[-500:]})


def deep_link(code: str) -> str:
    return f"https://t.me/{BOT_USERNAME}?start={code}"


def permanent_link(code: str) -> str | None:
    """Custom domain permanent link (if PUBLIC_DOMAIN set)."""
    if not PUBLIC_DOMAIN:
        return None
    return f"{PUBLIC_DOMAIN}/{code}"


# Join tracking (for force-sub)
def mark_joined(user_id: int, chat_id: int):
    if not _mongo_clients:
        return
    for _, _, db in _mongo_clients:
        try:
            db.joins.update_one(
                {"user_id": int(user_id), "chat_id": int(chat_id)},
                {"$set": {"joined_at": datetime.now(timezone.utc).isoformat()}},
                upsert=True,
            )
            return
        except Exception:
            pass


def unmark_joined(user_id: int, chat_id: int):
    if not _mongo_clients:
        return
    for _, _, db in _mongo_clients:
        try:
            db.joins.delete_one({"user_id": int(user_id), "chat_id": int(chat_id)})
        except Exception:
            pass


# ================== FORCE JOIN ==================
def _is_member_status(status) -> bool:
    if status is None:
        return False
    if isinstance(status, str):
        return status in ("member", "administrator", "creator", "restricted")
    return status in (
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.OWNER,
        ChatMemberStatus.RESTRICTED,
    )


async def resolve_force_channel_ids(bot):
    """Resolve usernames to chat_ids at startup."""
    channels = get_force_channels()
    for ch in channels:
        if ch.get("chat_id"):
            continue
        uname = ch.get("username")
        if not uname:
            continue
        try:
            chat = await bot.get_chat(f"@{uname}")
            ch["chat_id"] = chat.id
            logger.info(f"Force channel resolved: @{uname} -> {chat.id}")
        except Exception as e:
            logger.warning(f"Could not resolve @{uname}: {e}")


async def check_joins(bot, user_id: int) -> list:
    """Return list of channels the user is NOT in."""
    missing = []
    for ch in get_force_channels():
        try:
            target = ch.get("chat_id") or f"@{ch['username']}"
            member = await bot.get_chat_member(chat_id=target, user_id=user_id)
            if not _is_member_status(member.status):
                missing.append(ch)
            else:
                # record join
                if ch.get("chat_id"):
                    mark_joined(user_id, ch["chat_id"])
        except Exception as e:
            logger.warning(f"check_joins {ch.get('username')}: {e}")
            missing.append(ch)
    return missing




def admin_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("📁 My Links"), KeyboardButton("➕ New Link")],
            [KeyboardButton("📊 Stats"), KeyboardButton("❓ Help")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def files_keyboard(code: str, files: list) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("＋ Add files", callback_data=f"m:addfiles:{code}")]]
    for i, f in enumerate(files[:25]):
        name = (f.get("file_name") or f"File {i+1}")[:28]
        rows.append([InlineKeyboardButton(f"{i+1}. {name}", callback_data=f"m:file:{code}:{i}")])
    rows.append([InlineKeyboardButton("← Back", callback_data=f"m:panel:{code}")])
    return InlineKeyboardMarkup(rows)


def file_item_keyboard(code: str, index: int, total: int) -> InlineKeyboardMarkup:
    rows = []
    move = []
    if index > 0:
        move.append(InlineKeyboardButton("↑ Move up", callback_data=f"m:fileup:{code}:{index}"))
    if index < total - 1:
        move.append(InlineKeyboardButton("↓ Move down", callback_data=f"m:filedn:{code}:{index}"))
    if move:
        rows.append(move)
    rows.append([InlineKeyboardButton("🗑 Remove", callback_data=f"m:filerm:{code}:{index}")])
    rows.append([InlineKeyboardButton("← Back to files", callback_data=f"m:files:{code}")])
    return InlineKeyboardMarkup(rows)


def join_keyboard():
    buttons = []
    for ch in get_force_channels():
        url = ch.get("url") or f"https://t.me/{ch.get('username')}"
        buttons.append(
            [InlineKeyboardButton(f"📢 Join {ch.get('title') or ch.get('username')}", url=url)]
        )
    buttons.append(
        [InlineKeyboardButton("✓  I Joined — Verify", callback_data="check_join")]
    )
    return InlineKeyboardMarkup(buttons)


async def notify_left(bot, ch: dict, user_id: int):
    """DM user immediately when they leave a force-sub channel."""
    key = (user_id, ch.get("chat_id") or ch.get("username"))
    now = time.time()
    if now - _LEFT_DM_AT.get(key, 0) < LEFT_DM_GAP_SEC:
        return
    _LEFT_DM_AT[key] = now
    try:
        title = ch.get("title") or ch.get("username") or "the channel"
        url = ch.get("url") or (f"https://t.me/{ch['username']}" if ch.get("username") else None)
        text = (
            f"😡 <b>Dude, why you left from this Channel {title}?</b>\n\n"
            "Please join it again, otherwise you can't use me 🥺"
        )
        markup = None
        if url:
            markup = InlineKeyboardMarkup(
                [[InlineKeyboardButton(f"✅ Join Now - {title}", url=url)]]
            )
        await bot.send_message(
            user_id,
            text,
            reply_markup=markup,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        logger.info(f"[ForceSub] left-DM sent: user {user_id} left {title}")
    except Exception as e:
        # user never started bot or blocked it
        logger.info(f"[ForceSub] left-DM skipped: {e}")


async def on_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Instant detection when someone leaves / joins force-sub channels.
    Bot MUST be admin in those channels and receive chat_member updates.
    """
    try:
        result: ChatMemberUpdated = update.chat_member
        if not result or not result.chat:
            return
        chat_id = result.chat.id
        # find matching force channel
        ch = None
        for c in FORCE_CHANNELS:
            if c.get("chat_id") == chat_id:
                ch = c
                break
            if c.get("username") and result.chat.username and c["username"].lower() == result.chat.username.lower():
                ch = c
                ch["chat_id"] = chat_id
                break
        if not ch:
            return

        old = result.old_chat_member
        new = result.new_chat_member
        member = new or old
        user = getattr(member, "user", None) if member else None
        if not user or user.is_bot:
            return

        old_status = old.status if old else None
        new_status = new.status if new else None
        logger.info(
            f"[ForceSub] user {user.id} {old_status} -> {new_status} in {ch.get('title')}"
        )

        # User joined / is member
        if _is_member_status(new_status):
            mark_joined(user.id, chat_id)
            return

        # User left / banned / kicked
        unmark_joined(user.id, chat_id)

        # Only DM on real "left" (not ban/kick by admin)
        was_in = _is_member_status(old_status)
        is_banned = new_status == ChatMemberStatus.BANNED or (
            isinstance(new_status, str) and new_status == "kicked"
        )
        if is_banned or not was_in or is_admin(user.id) or is_owner(user.id):
            return
        await notify_left(context.bot, ch, user.id)
    except Exception as e:
        logger.error(f"[ForceSub] chat_member error: {e}")


# ================== FILE HELPERS ==================
def extract_file(message) -> dict | None:
    if message.video:
        v = message.video
        return {
            "type": "video",
            "file_id": v.file_id,
            "file_unique_id": v.file_unique_id,
            "file_name": getattr(v, "file_name", None) or f"video_{v.file_unique_id[:8]}.mp4",
            "file_size": v.file_size,
            "duration": v.duration,
            "mime_type": getattr(v, "mime_type", "video/mp4"),
            "caption": message.caption or "",
        }
    if message.document:
        d = message.document
        return {
            "type": "document",
            "file_id": d.file_id,
            "file_unique_id": d.file_unique_id,
            "file_name": d.file_name or f"file_{d.file_unique_id[:8]}",
            "file_size": d.file_size,
            "mime_type": d.mime_type,
            "caption": message.caption or "",
        }
    if message.audio:
        a = message.audio
        return {
            "type": "audio",
            "file_id": a.file_id,
            "file_unique_id": a.file_unique_id,
            "file_name": a.file_name or f"audio_{a.file_unique_id[:8]}.mp3",
            "file_size": a.file_size,
            "duration": a.duration,
            "mime_type": a.mime_type,
            "caption": message.caption or "",
        }
    if message.photo:
        p = message.photo[-1]
        return {
            "type": "photo",
            "file_id": p.file_id,
            "file_unique_id": p.file_unique_id,
            "file_name": f"photo_{p.file_unique_id[:8]}.jpg",
            "file_size": p.file_size,
            "caption": message.caption or "",
        }
    return None


def human_size(size: int | None) -> str:
    if not size:
        return ""
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


# ================== MANAGEMENT PANEL ==================
def mgmt_keyboard(code: str, link: dict | None = None) -> InlineKeyboardMarkup:
    paused = bool(link and link.get("paused"))
    pause_btn = "▶️ Resume" if paused else "⏸ Pause"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📤 Share", callback_data=f"m:share:{code}"),
                InlineKeyboardButton("📋 Copy link", callback_data=f"m:copy:{code}"),
            ],
            [
                InlineKeyboardButton("📊 Stats", callback_data=f"m:stats:{code}"),
                InlineKeyboardButton("📁 Files", callback_data=f"m:files:{code}"),
            ],
            [
                InlineKeyboardButton("✏️ Rename", callback_data=f"m:rename:{code}"),
                InlineKeyboardButton("⚙️ Settings", callback_data=f"m:settings:{code}"),
            ],
            [
                InlineKeyboardButton(pause_btn, callback_data=f"m:pause:{code}"),
                InlineKeyboardButton("🗑 Delete", callback_data=f"m:delete:{code}"),
            ],
            [InlineKeyboardButton("← Back", callback_data="m:close")],
        ]
    )



def settings_keyboard(code: str, link: dict) -> InlineKeyboardMarkup:
    expires = "Never" if not link.get("expires_at") else str(link.get("expires_at"))[:16]
    people = "Anyone" if not link.get("max_people") else f"Max {link.get('max_people')}"
    pwd = "On ✅" if link.get("password") else "Off"
    auto = f"{int((link.get('auto_delete_sec') or 120) // 60)} min"
    no_save = "On ✅" if link.get("prevent_forward") else "Off"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"⏳ Expires: {expires}", callback_data=f"s:expires:{code}")],
            [InlineKeyboardButton(f"👥 People: {people}", callback_data=f"s:people:{code}")],
            [InlineKeyboardButton(f"🔑 Password: {pwd}", callback_data=f"s:password:{code}")],
            [InlineKeyboardButton(f"🗑 Auto-delete: {auto}", callback_data=f"s:autodel:{code}")],
            [InlineKeyboardButton(f"🛡 No saving/sharing: {no_save}", callback_data=f"s:nosave:{code}")],
            [InlineKeyboardButton("↩️ Reset to Default", callback_data=f"s:reset:{code}")],
            [InlineKeyboardButton("← Back to Panel", callback_data=f"m:panel:{code}")],
        ]
    )


async def send_management_panel(bot, chat_id: int, code: str, link: dict):
    title = link.get("title") or code
    files_count = len(link.get("files") or [])
    opens = link.get("opens") or 0
    unique = len(link.get("unique_openers") or [])
    status = "Paused" if link.get("paused") else "Active"
    tg = deep_link(code)
    perm = permanent_link(code)
    links_block = f"*Telegram*\n`{tg}`\n"
    if perm:
        links_block += f"\n*Permanent*\n`{perm}`\n"
    text = (
        f"✦ *Link ready*\n"
        f"━━━━━━━━━━━━━━━━\n\n"
        f"`{title}`\n"
        f"*{files_count}* files  ·  *{unique}* people  ·  *{opens}* opens\n"
        f"Status · *{status}*\n\n"
        f"{links_block}\n"
        f"_Controls below_"
    )
    await bot.send_message(
        chat_id,
        text,
        parse_mode=ParseMode.MARKDOWN,
        disable_web_page_preview=True,
        reply_markup=mgmt_keyboard(code, link),
    )


# ================== NOTIFY HELPERS ==================
_offline_notified = False


async def post_link_to_shared_channel(bot, code: str, link: dict):
    """Post the generated link after its stored files in the shared LOG/STORAGE channel."""
    if not LOG_CHANNEL:
        return
    title = str(link.get("title") or code)
    files = link.get("files") or []
    permanent = permanent_link(code)
    telegram_url = deep_link(code)
    lines = [
        "🔗 NEW PERMANENT LINK",
        f"📦 {title}",
        f"📁 Files: {len(files)}",
        "",
    ]
    # Include each filename so the channel post identifies the complete bundle.
    for index, item in enumerate(files, 1):
        name = str(item.get("file_name") or item.get("name") or f"File {index}")
        lines.append(f"{index}. {name[:180]}")
    lines.extend(["", "🌐 Permanent Link:", permanent or telegram_url])
    if permanent:
        lines.extend(["", "📱 Telegram Bot Link:", telegram_url])
    lines.extend(["", f"🆔 Link ID: {code}"])
    try:
        await bot.send_message(
            chat_id=LOG_CHANNEL,
            text="\n".join(lines)[:4000],
            disable_web_page_preview=True,
        )
    except Exception as e:
        logger.exception("Could not post generated link to shared channel: %s", e)
        raise


async def notify_status(bot, text: str, parse_mode=ParseMode.MARKDOWN):
    """Send status to owner + optional LOG_CHANNEL."""
    targets = [OWNER_ID]
    if LOG_CHANNEL:
        targets.append(LOG_CHANNEL)
    for target in targets:
        if not target:
            continue
        try:
            chat_id = int(target) if str(target).lstrip("-").isdigit() else target
            await bot.send_message(chat_id, text, parse_mode=parse_mode, disable_web_page_preview=True)
        except Exception as e:
            logger.warning(f"notify_status {target}: {e}")


async def notify_offline(bot):
    """Send offline message once (graceful SIGTERM path)."""
    global _offline_notified
    if _offline_notified:
        return
    _offline_notified = True
    try:
        await asyncio.wait_for(
            notify_status(bot, "🔴 SKxLinks is going offline", parse_mode=None),
            timeout=8.0,
        )
    except Exception as e:
        logger.warning(f"Offline notification failed: {e}")


# ================== COMMANDS ==================
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    track_user(user.id, user.username, user.first_name)
    args = context.args

    if args:
        code = args[0].strip()
        await handle_deep_link(update, context, code)
        return

    if is_admin(user.id):
        name = user.first_name or "Owner"
        safe_name = (
            str(name).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        text = (
            "✨ <b>SKxLinks Control</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"👋 Welcome back, <b>{safe_name}</b>!\n\n"
            "📁 Send files → get a permanent share link.\n"
            "🔐 Manage force-join, limits & delivery.\n\n"
            "👇 Choose an action below."
        )
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=_owner_home_kb(),
        )
        # Persistent bottom menu like premium file bots
        await update.message.reply_text(
            "Quick actions below 👇",
            reply_markup=admin_reply_keyboard(),
        )
    else:
        await update.message.reply_text(
            copy_text("welcome_user"),
            parse_mode=ParseMode.MARKDOWN,
        )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Open a shared link to receive files.")
        return
    text = (
        "✦ *SKxLinks — Guide*\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "1. Send `/new` or drop files directly\n"
        "2. Upload all files in one go\n"
        "3. Tap *Done — Generate Link*\n"
        "4. You get Telegram + permanent links\n\n"
        "*From the panel:*\n"
        "• Stats · Rename · Pause · Delete\n"
        "• Auto-delete time, Password, Settings\n\n"
        "/mylinks — recent links\n"
        "/stats — bot usage\n"
        "/broadcast <msg> — sab users ko message\n"
        "/addadmin <id> — naya admin (owner only)\n"
        "/cancel — cancel current action"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    context.user_data["files"] = []
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✓  Done — Generate Link", callback_data="done_files")],
            [InlineKeyboardButton("Clear", callback_data="clear_files")],
            [InlineKeyboardButton("Cancel", callback_data="cancel_collect")],
        ]
    )
    context.user_data.pop("collect_status_msg_id", None)
    await update.message.reply_text(
        "📁 *Collecting files*\n\n"
        "Send videos, documents, photos or audio.\n"
        "You can send many files.\n\n"
        "When ready, tap *✅ Done — Generate Link*.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb,
    )
    return COLLECTING_FILES


async def mylinks_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    user_id = update.effective_user.id
    links = []
    for _, _, db in _mongo_clients:
        try:
            cursor = db.links.find({"created_by": user_id}).sort("created_at", -1).limit(12)
            for doc in cursor:
                doc.pop("_id", None)
                links.append(doc)
            if links:
                break
        except Exception:
            pass
    if not links:
        await update.message.reply_text("No links created yet.")
        return
    text = "*Your Recent Links*\n\n"
    buttons = []
    for link in links[:10]:
        title = (link.get("title") or link["code"])[:28]
        opens = link.get("opens") or 0
        text += f"• `{title}` — 👁 {opens}\n"
        buttons.append(
            [InlineKeyboardButton(f"📦 {title}", callback_data=f"m:panel:{link['code']}")]
        )
    await update.message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, reply_markup=InlineKeyboardMarkup(buttons)
    )


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    total_links = 0
    total_users = 0
    clusters = []
    for label, client, db in _mongo_clients:
        try:
            n = db.links.count_documents({})
            u = db.users.count_documents({})
            total_links += n
            total_users = max(total_users, u)
            # escape for HTML — underscores in labels break Markdown
            safe = (
                str(label)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            clusters.append(f"• <code>{safe}</code>: {n} links")
        except Exception:
            clusters.append(f"• <code>{label}</code>: error")
    text = (
        "📊 <b>Bot Stats</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"🔗 Total links: <b>{total_links}</b>\n"
        f"👥 Tracked users: <b>{total_users}</b>\n"
        f"🗄 Clusters: <b>{len(_mongo_clients)}</b>\n"
        f"📢 Force channels: <b>{len(get_force_channels())}</b>\n\n"
        + ("\n".join(clusters) if clusters else "No MongoDB connected")
    )
    try:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.warning(f"stats_cmd send failed: {e}")
        await update.message.reply_text(
            f"📊 Bot Stats\n\nLinks: {total_links}\nUsers: {total_users}\nClusters: {len(_mongo_clients)}"
        )


async def broadcast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        await update.message.reply_text("Owner only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /broadcast Your message here")
        return
    text = " ".join(context.args)
    users = get_all_user_ids()
    if not users:
        await update.message.reply_text("No users tracked yet.")
        return
    await update.message.reply_text(f"Broadcast start… {len(users)} users")
    ok, fail = 0, 0
    for uid in users:
        try:
            await context.bot.send_message(uid, text)
            ok += 1
            await asyncio.sleep(0.05)
        except Exception:
            fail += 1
    await update.message.reply_text(f"✅ Done. Sent: {ok} | Failed: {fail}")


async def add_admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /addadmin <user_id>")
        return
    try:
        uid = int(context.args[0])
        ADMINS.add(uid)
        save_admins(ADMINS)
        await update.message.reply_text(f"✅ Admin added: `{uid}`", parse_mode=ParseMode.MARKDOWN)
    except Exception:
        await update.message.reply_text("Invalid ID")


async def remove_admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /removeadmin <user_id>")
        return
    try:
        uid = int(context.args[0])
        if uid == OWNER_ID:
            await update.message.reply_text("Owner cannot be removed.")
            return
        ADMINS.discard(uid)
        save_admins(ADMINS)
        await update.message.reply_text(f"✅ Admin removed: `{uid}`", parse_mode=ParseMode.MARKDOWN)
    except Exception:
        await update.message.reply_text("Invalid ID")


# ================== COLLECT FILES ==================

async def _update_collect_status(update, context, text: str, reply_markup):
    """Edit a single progress message instead of flooding the chat."""
    chat_id = update.effective_chat.id
    mid = context.user_data.get("collect_status_msg_id")
    if mid:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=mid,
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
            )
            return
        except Exception:
            pass
    m = await update.message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=reply_markup
    )
    context.user_data["collect_status_msg_id"] = m.message_id


async def collect_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    f = extract_file(update.message)
    if not f:
        await update.message.reply_text("Send video, document, photo, or audio only.")
        return COLLECTING_FILES

    # Keep the original incoming message reference until the admin presses Done.
    # Files are copied to STORAGE_CHANNEL at link-generation time, not from file_id.
    f["_source_chat_id"] = update.message.chat_id
    f["_source_message_id"] = update.message.message_id
    files = context.user_data.setdefault("files", [])
    files.append(f)
    count = len(files)
    name = f.get("file_name") or "file"
    size = human_size(f.get("file_size"))

    add_code = context.user_data.get("add_to_code")
    if add_code:
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("✅ Done — Add to link", callback_data=f"m:adddone:{add_code}")],
                [InlineKeyboardButton("❌ Cancel", callback_data=f"m:files:{add_code}")],
            ]
        )
        lines = [f"✅ <b>Queued · {count} file(s)</b>", ""]
        for i, item in enumerate(files[-8:], 1):
            n = item.get("file_name") or f"File {i}"
            lines.append(f"{i}. <code>{n[:40]}</code> {human_size(item.get('file_size'))}")
        if count > 8:
            lines.append(f"… +{count-8} more")
        text = "\n".join(lines)
        await _update_collect_status(update, context, text, kb)
        return COLLECTING_FILES

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Done — Generate Link", callback_data="done_files")],
            [InlineKeyboardButton("🗑 Clear All", callback_data="clear_files")],
            [InlineKeyboardButton("❌ Cancel", callback_data="cancel_collect")],
        ]
    )
    lines = [f"📦 <b>Collecting · {count} file(s)</b>", ""]
    for i, item in enumerate(files[-8:], 1):
        n = item.get("file_name") or f"File {i}"
        lines.append(f"{i}. <code>{n[:40]}</code> {human_size(item.get('file_size'))}")
    if count > 8:
        lines.append(f"… +{count-8} more")
    lines.append("")
    lines.append("Tap <b>Done</b> when finished.")
    text = "\n".join(lines)
    await _update_collect_status(update, context, text, kb)
    return COLLECTING_FILES


async def collect_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = query.message.chat_id

    if data == "cancel_collect":
        context.user_data.pop("files", None)
        context.user_data.pop("collect_status_msg_id", None)
        context.user_data.pop("add_to_code", None)
        await query.edit_message_text("❌ Cancelled.")
        return ConversationHandler.END

    if data == "clear_files":
        context.user_data["files"] = []
        await query.edit_message_text(
            "Cleared. Send files to continue.",
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✓  Done — Generate Link", callback_data="done_files")],
                    [InlineKeyboardButton("Cancel", callback_data="cancel_collect")],
                ]
            ),
        )
        return COLLECTING_FILES

    if data == "start_collect":
        context.user_data["files"] = []
        await query.edit_message_text(
            "✦ *Collecting files*\n\nSend videos, documents, photos or audio.\nWhen finished, tap *Done — Generate Link*.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✓  Done — Generate Link", callback_data="done_files")],
                    [InlineKeyboardButton("Cancel", callback_data="cancel_collect")],
                ]
            ),
        )
        return COLLECTING_FILES

    if data == "done_files":
        files = context.user_data.get("files") or []
        if not files:
            await query.answer("Add at least one file first.", show_alert=True)
            return COLLECTING_FILES
        if not mongo_ready():
            await query.edit_message_text("⚠️ MongoDB is not connected. Set MONGO_URI.")
            return ConversationHandler.END

        if not STORAGE_CHANNEL:
            await query.edit_message_text(
                "⚠️ <b>LOG_CHANNEL not set</b>\n\n"
                "In Render Environment add:\n"
                "<code>LOG_CHANNEL=-100xxxxxxxxxx</code>\n\n"
                "This channel stores files + logs.\n"
                "Make the bot <b>Admin</b> in that channel.",
                parse_mode=ParseMode.HTML,
            )
            return ConversationHandler.END

        await query.edit_message_text(
            f"⏳ <b>Saving {len(files)} file(s)</b> to storage channel…",
            parse_mode=ParseMode.HTML,
        )

        # Copy each original incoming message into the permanent storage channel.
        # Store channel/message IDs in MongoDB so another Bot token can deliver them later.
        stored_files = []
        try:
            for index, item in enumerate(files, 1):
                source_chat_id = item.get("_source_chat_id")
                source_message_id = item.get("_source_message_id")
                if not source_chat_id or not source_message_id:
                    raise RuntimeError(f"File {index}: original Telegram message reference missing")

                copied = await context.bot.copy_message(
                    chat_id=STORAGE_CHANNEL,
                    from_chat_id=source_chat_id,
                    message_id=source_message_id,
                )
                saved_item = {k: v for k, v in item.items() if not k.startswith("_")}
                saved_item["storage_chat_id"] = STORAGE_CHANNEL
                saved_item["storage_message_id"] = copied.message_id
                stored_files.append(saved_item)
                await asyncio.sleep(0.05)
        except Exception as e:
            logger.exception("Storage Channel copy failed")
            await query.edit_message_text(
                "❌ <b>Could not save files to storage channel</b>\n\n"
                f"<code>{str(e)[:500]}</code>\n\n"
                "Check:\n"
                "• <b>LOG_CHANNEL</b> env is set to channel ID (-100…)\n"
                "• Bot is <b>Admin</b> in that channel\n"
                "• Channel ID is correct\n\n"
                "Link was not generated.",
                parse_mode=ParseMode.HTML,
            )
            return ConversationHandler.END

        title = files[0].get("file_name") or f"Files ({len(files)})"
        if len(title) > 50:
            title = title[:47] + "..."

        doc = {
            "title": title,
            "files": stored_files,
            "created_by": query.from_user.id,
        }
        try:
            code = save_link(doc)
        except Exception as e:
            await context.bot.send_message(chat_id, f"⚠️ Save failed: {e}")
            return ConversationHandler.END

        context.user_data.pop("files", None)
        context.user_data.pop("collect_status_msg_id", None)
        link = get_link(code) or doc
        try:
            # The file copies were posted above; post this bundle's link after them.
            await post_link_to_shared_channel(context.bot, code, link)
        except Exception:
            await context.bot.send_message(
                chat_id,
                "⚠️ Link MongoDB mein save ho gaya aur files channel mein hain, "
                "lekin link ka channel post nahi ho paya. Channel permissions check karo."
            )
        await send_management_panel(context.bot, chat_id, code, link)
        return ConversationHandler.END

    return COLLECTING_FILES


# ================== DEEP LINK DELIVERY ==================
async def handle_deep_link(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str):
    user = update.effective_user
    chat_id = update.effective_chat.id
    msg = update.effective_message
    track_user(user.id, user.username, user.first_name)

    link = get_link(code)
    if not link:
        await msg.reply_text(copy_text("invalid_link"))
        return

    if link.get("expires_at"):
        try:
            exp = datetime.fromisoformat(link["expires_at"].replace("Z", "+00:00"))
            if datetime.now(timezone.utc) > exp:
                await msg.reply_text("⏳ This link has expired.")
                return
        except Exception:
            pass

    if link.get("paused"):
        await msg.reply_text(copy_text("paused"))
        return

    if link.get("max_people"):
        unique = len(link.get("unique_openers") or [])
        if unique >= int(link["max_people"]) and user.id not in (link.get("unique_openers") or []):
            await msg.reply_text("👥 This link has reached its people limit.")
            return

    if link.get("password"):
        context.user_data["pending_code"] = code
        context.user_data["awaiting_password"] = True
        await msg.reply_text("🔑 This link is password protected.\nEnter the password:")
        return

    if get_force_channels():
        missing = await check_joins(context.bot, user.id)
        if missing:
            context.user_data["pending_code"] = code
            names = ", ".join(c.get("title") or c.get("username") for c in missing)
            await msg.reply_text(
                copy_text("access_locked", names=names),
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=join_keyboard(),
            )
            return

    await deliver_files(context, chat_id, link, user.id)


async def check_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    code = context.user_data.get("pending_code")
    if not code:
        await query.answer("Session expired. Open the link again.", show_alert=True)
        return

    missing = await check_joins(context.bot, query.from_user.id)
    if missing:
        names = ", ".join(c.get("title") or c.get("username") for c in missing)
        await query.answer(f"Still missing: {names}", show_alert=True)
        # Refresh the lock message so user still has the button
        try:
            await query.edit_message_text(
                copy_text("access_locked", names=names),
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=join_keyboard(),
            )
        except Exception:
            pass
        return

    link = get_link(code)
    if not link:
        await query.answer("Link is invalid.", show_alert=True)
        await query.edit_message_text("✗ This link is invalid or was removed.")
        return

    await query.answer("Verified ✓")
    try:
        await query.edit_message_text("✓ Access verified — delivering files…")
    except Exception:
        pass
    context.user_data.pop("pending_code", None)
    await deliver_files(context, query.message.chat_id, link, query.from_user.id)


async def upload_legacy_file_to_storage(bot, file_info: dict):
    """Upload a legacy Bot-scoped file_id into the shared Storage Channel."""
    if not STORAGE_CHANNEL:
        raise RuntimeError("STORAGE_CHANNEL is not configured")
    file_id = file_info.get("file_id")
    if not file_id:
        raise RuntimeError("legacy file_id is missing")
    kind = file_info.get("type")
    caption = (file_info.get("caption") or "")[:1024]
    if kind == "video":
        msg = await bot.send_video(
            chat_id=STORAGE_CHANNEL, video=file_id, caption=caption,
            supports_streaming=True
        )
    elif kind == "audio":
        msg = await bot.send_audio(chat_id=STORAGE_CHANNEL, audio=file_id, caption=caption)
    elif kind == "photo":
        msg = await bot.send_photo(chat_id=STORAGE_CHANNEL, photo=file_id, caption=caption)
    else:
        msg = await bot.send_document(chat_id=STORAGE_CHANNEL, document=file_id, caption=caption)
    return msg.message_id


async def migrate_storage_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner-only one-time migration of old Mongo file_id records to Storage Channel."""
    if not is_owner(update.effective_user.id):
        return
    if not STORAGE_CHANNEL:
        await update.message.reply_text("⚠️ Render mein LOG_CHANNEL set karo. Isi shared channel mein files aur logs rahenge; Bot ko ADMIN banao.")
        return
    if not _mongo_clients:
        await update.message.reply_text("⚠️ MongoDB is not connected.")
        return

    status = await update.message.reply_text("⏳ Old links ki files Storage Channel mein migrate ho rahi hain. Please wait...")
    migrated = 0
    already = 0
    failed = 0
    scanned = 0

    for label, client, db in _mongo_clients:
        try:
            cursor = db.links.find({})
            for doc in cursor:
                scanned += 1
                files = doc.get("files") or []
                changed = False
                for item in files:
                    if item.get("storage_chat_id") and item.get("storage_message_id"):
                        already += 1
                        continue
                    try:
                        message_id = await upload_legacy_file_to_storage(context.bot, item)
                        item["storage_chat_id"] = STORAGE_CHANNEL
                        item["storage_message_id"] = message_id
                        changed = True
                        migrated += 1
                        await asyncio.sleep(0.05)
                    except Exception as e:
                        failed += 1
                        logger.warning("Storage migration failed for link %s on %s: %s", doc.get("code"), label, e)
                if changed:
                    db.links.update_one({"_id": doc["_id"]}, {"$set": {"files": files}})
        except Exception as e:
            logger.exception("Could not scan Mongo %s during storage migration", label)
            failed += 1

    await status.edit_text(
        "✅ Storage migration finished.\n\n"
        f"Links scanned: {scanned}\n"
        f"Files migrated: {migrated}\n"
        f"Already in Storage Channel: {already}\n"
        f"Failed: {failed}\n\n"
        "Token change karne se pehle Failed count zero hona chahiye."
    )


async def deliver_files(context, chat_id: int, link: dict, user_id: int):
    code = link.get("code")
    if code:
        increment_opens(code, user_id)

    files = link.get("files") or []
    auto_sec = int(link.get("auto_delete_sec") or DELETE_AFTER_SEC)
    mins = max(1, auto_sec // 60)

    notice = await context.bot.send_message(
        chat_id,
        copy_text("preparing", n=len(files), mins=mins),
        parse_mode=ParseMode.MARKDOWN,
    )

    msg_ids = [notice.message_id]
    total = len(files)
    for i, f in enumerate(files, 1):
        try:
            parts = []
            if total > 1:
                parts.append(f"{i}/{total}")
            if f.get("caption"):
                parts.append(f["caption"])
            caption = "\n".join(parts) if parts else None
            # Preferred path: copy from the shared Storage Channel. This works
            # across Bot token changes as long as the new Bot is an ADMIN/member
            # of the same channel and the stored channel message still exists.
            if f.get("storage_chat_id") and f.get("storage_message_id"):
                copied = await context.bot.copy_message(
                    chat_id=chat_id,
                    from_chat_id=f["storage_chat_id"],
                    message_id=int(f["storage_message_id"]),
                    caption=(caption[:1024] if caption else None),
                )
                delivered_message_id = copied.message_id
            else:
                # One-time lazy migration for old links: while the old file_id is
                # still valid for this Bot token, copy it into the shared Storage
                # Channel and persist the channel/message reference in MongoDB.
                if STORAGE_CHANNEL and f.get("file_id"):
                    stored_message_id = await upload_legacy_file_to_storage(context.bot, f)
                    f["storage_chat_id"] = STORAGE_CHANNEL
                    f["storage_message_id"] = stored_message_id
                    # Persist each migrated file immediately so later Bot-token
                    # changes won't depend on the old Bot's file_id.
                    if code:
                        update_link(code, {"files": files})

                    copied = await context.bot.copy_message(
                        chat_id=chat_id,
                        from_chat_id=STORAGE_CHANNEL,
                        message_id=stored_message_id,
                        caption=(caption[:1024] if caption else None),
                    )
                    delivered_message_id = copied.message_id
                else:
                    # Legacy fallback only; this cannot survive a Bot-token change.
                    logger.warning(
                        "Link %s file %s has no Storage Channel reference; using legacy file_id",
                        code, i
                    )
                    if f["type"] == "video":
                        m = await context.bot.send_video(
                            chat_id, video=f["file_id"], caption=(caption[:1024] if caption else None), supports_streaming=True
                        )
                    elif f["type"] == "document":
                        m = await context.bot.send_document(
                            chat_id, document=f["file_id"], caption=(caption[:1024] if caption else None)
                        )
                    elif f["type"] == "audio":
                        m = await context.bot.send_audio(
                            chat_id, audio=f["file_id"], caption=(caption[:1024] if caption else None)
                        )
                    elif f["type"] == "photo":
                        m = await context.bot.send_photo(
                            chat_id, photo=f["file_id"], caption=(caption[:1024] if caption else None)
                        )
                    else:
                        m = await context.bot.send_document(
                            chat_id, document=f["file_id"], caption=(caption[:1024] if caption else None)
                        )
                    delivered_message_id = m.message_id

            msg_ids.append(delivered_message_id)
            await asyncio.sleep(0.05)
        except Exception as e:
            logger.warning(f"Send file {i}: {e}")

    warn = await context.bot.send_message(
        chat_id,
        copy_text("auto_del", mins=mins),
        parse_mode=ParseMode.MARKDOWN,
    )
    msg_ids.append(warn.message_id)

    async def _del():
        await asyncio.sleep(auto_sec)
        for mid in msg_ids:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            except Exception:
                pass

    asyncio.create_task(_del())


# ================== MANAGEMENT CALLBACKS ==================
async def mgmt_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    user_id = query.from_user.id
    if not is_admin(user_id):
        await query.answer("Admin only", show_alert=True)
        return
    await query.answer()

    if data == "m:close":
        try:
            await query.message.delete()
        except Exception:
            pass
        return

    parts = data.split(":")
    if len(parts) < 2:
        return
    action = parts[1]
    code = parts[2] if len(parts) > 2 else None

    if action == "panel" and code:
        link = get_link(code)
        if not link:
            await query.edit_message_text("Link not found.")
            return
        title = link.get("title") or code
        files_count = len(link.get("files") or [])
        opens = link.get("opens") or 0
        unique = len(link.get("unique_openers") or [])
        status = "Paused" if link.get("paused") else "Active"
        text = (
            f"🔗 *YOUR LINK*\n\n"
            f"📦 `{title}`\n"
            f"*{files_count} files* · 👥 *{unique}* people · 👁 *{opens}* opens\n"
            f"Status: {status}\n\n"
            f"`{deep_link(code)}`\n\n"
            f"_Controls below_"
        )
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True,
            reply_markup=mgmt_keyboard(code, link),
        )
        return

    if not code:
        return
    link = get_link(code)
    if not link:
        await query.edit_message_text("Link not found or already deleted.")
        return

    if action in ("share", "copy"):
        await query.message.reply_text(
            f"🔗 *Link:*\n`{deep_link(code)}`",
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True,
        )
        return

    if action == "stats":
        opens = link.get("opens") or 0
        unique = len(link.get("unique_openers") or [])
        created = (link.get("created_at") or "")[:19].replace("T", " ")
        status = "Paused" if link.get("paused") else "Active"
        auto = int((link.get("auto_delete_sec") or 120) // 60)
        await query.edit_message_text(
            f"📊 *Stats*\n\n"
            f"📦 `{link.get('title')}`\n\n"
            f"👁 Total opens: *{opens}*\n"
            f"👥 Unique people: *{unique}*\n"
            f"📅 Created: `{created}`\n"
            f"Status: {status}\n"
            f"Auto-delete: *{auto} min*\n"
            f"Password: *{'Yes' if link.get('password') else 'No'}*\n"
            f"DB: `{link.get('_mongo_label', '?')}`",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("← Back", callback_data=f"m:panel:{code}")]]
            ),
        )
        return

    if action == "files":
        files = link.get("files") or []
        title = link.get("title") or code
        text = (
            f"📁 <b>Files</b>\n"
            f"━━━━━━━━━━━━━━━━\n\n"
            f"<code>{title}</code> · <b>{len(files)}</b> file(s)\n\n"
            "Tap a file to move or remove it."
        )
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=files_keyboard(code, files),
        )
        return

    if action == "addfiles" and code:
        context.user_data["add_to_code"] = code
        context.user_data["files"] = []
        await query.edit_message_text(
            "＋ <b>Add files</b>\n\nSend files to append to this link.\nWhen done, tap <b>Done — Add to link</b>.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✓ Done — Add to link", callback_data=f"m:adddone:{code}")],
                    [InlineKeyboardButton("Cancel", callback_data=f"m:files:{code}")],
                ]
            ),
        )
        return

    if action == "adddone" and code:
        pending = context.user_data.get("files") or []
        if not pending:
            await query.answer("Send at least one file first.", show_alert=True)
            return
        if not STORAGE_CHANNEL:
            await query.answer("LOG_CHANNEL not set", show_alert=True)
            return
        await query.edit_message_text(f"⏳ Saving {len(pending)} file(s)…")
        link = get_link(code) or link
        existing = list(link.get("files") or [])
        try:
            for index, item in enumerate(pending, 1):
                source_chat_id = item.get("_source_chat_id")
                source_message_id = item.get("_source_message_id")
                if not source_chat_id or not source_message_id:
                    continue
                copied = await context.bot.copy_message(
                    chat_id=STORAGE_CHANNEL,
                    from_chat_id=source_chat_id,
                    message_id=source_message_id,
                )
                saved = {k: v for k, v in item.items() if not k.startswith("_")}
                saved["storage_chat_id"] = STORAGE_CHANNEL
                saved["storage_message_id"] = copied.message_id
                existing.append(saved)
                await asyncio.sleep(0.05)
            update_link(code, {"files": existing})
            context.user_data.pop("files", None)
            context.user_data.pop("add_to_code", None)
            link = get_link(code)
            await query.edit_message_text(
                f"✓ Added. Link now has <b>{len(existing)}</b> file(s).",
                parse_mode=ParseMode.HTML,
            )
            if link:
                await send_management_panel(context.bot, query.message.chat_id, code, link)
        except Exception as e:
            logger.exception("add files failed")
            await query.edit_message_text(f"✗ Failed to add files: {e}")
        return

    if action == "file" and len(parts) >= 4:
        idx = int(parts[3])
        files = link.get("files") or []
        if idx < 0 or idx >= len(files):
            await query.answer("File not found", show_alert=True)
            return
        f = files[idx]
        name = f.get("file_name") or f"File {idx+1}"
        size = human_size(f.get("file_size"))
        text = (
            f"📄 <b>File</b>\n\n"
            f"<code>{name}</code>\n"
            f"{size} · {f.get('type') or 'file'}\n"
            f"Position {idx+1} of {len(files)}"
        )
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=file_item_keyboard(code, idx, len(files)),
        )
        return

    if action == "filerm" and len(parts) >= 4:
        idx = int(parts[3])
        files = list(link.get("files") or [])
        if idx < 0 or idx >= len(files):
            await query.answer("File not found", show_alert=True)
            return
        if len(files) <= 1:
            await query.answer("Cannot remove the last file. Delete the link instead.", show_alert=True)
            return
        removed = files.pop(idx)
        update_link(code, {"files": files})
        await query.answer("File removed")
        link = get_link(code) or link
        link["files"] = files
        title = link.get("title") or code
        text = (
            f"📁 <b>Files</b>\n━━━━━━━━━━━━━━━━\n\n"
            f"<code>{title}</code> · <b>{len(files)}</b> file(s)\n\n"
            "Tap a file to move or remove it."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=files_keyboard(code, files))
        return

    if action in ("fileup", "filedn") and len(parts) >= 4:
        idx = int(parts[3])
        files = list(link.get("files") or [])
        if idx < 0 or idx >= len(files):
            await query.answer("File not found", show_alert=True)
            return
        j = idx - 1 if action == "fileup" else idx + 1
        if j < 0 or j >= len(files):
            await query.answer("Cannot move further", show_alert=True)
            return
        files[idx], files[j] = files[j], files[idx]
        update_link(code, {"files": files})
        await query.answer("Moved")
        f = files[j]
        name = f.get("file_name") or f"File {j+1}"
        size = human_size(f.get("file_size"))
        text = (
            f"📄 <b>File</b>\n\n"
            f"<code>{name}</code>\n"
            f"{size} · {f.get('type') or 'file'}\n"
            f"Position {j+1} of {len(files)}"
        )
        await query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=file_item_keyboard(code, j, len(files))
        )
        return

    if action == "rename":
        context.user_data["rename_code"] = code
        await query.edit_message_text(
            f"✏️ *Rename*\n\nCurrent: `{link.get('title')}`\n\nSend the new title:",
            parse_mode=ParseMode.MARKDOWN,
        )
        return WAITING_RENAME

    if action == "pause":
        new_paused = not link.get("paused", False)
        update_link(code, {"paused": new_paused})
        link["paused"] = new_paused
        status = "⏸ Paused" if new_paused else "✅ Resumed"
        await query.answer(status, show_alert=True)
        title = link.get("title") or code
        files_count = len(link.get("files") or [])
        opens = link.get("opens") or 0
        unique = len(link.get("unique_openers") or [])
        text = (
            f"🔗 *YOUR LINK*\n\n"
            f"📦 `{title}`\n"
            f"*{files_count} files* · 👥 *{unique}* people · 👁 *{opens}* opens\n"
            f"Status: {status}\n\n"
            f"`{deep_link(code)}`\n\n"
            f"_Controls below_"
        )
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True,
            reply_markup=mgmt_keyboard(code, link),
        )
        return

    if action == "delete":
        await query.edit_message_text(
            f"🗑 *Delete this link?*\n\n`{link.get('title')}`\n\nYe permanent hai.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Yes, Delete", callback_data=f"m:delok:{code}"),
                        InlineKeyboardButton("❌ No", callback_data=f"m:panel:{code}"),
                    ]
                ]
            ),
        )
        return

    if action == "delok":
        delete_link(code)
        await query.edit_message_text("🗑 Link delete ho gaya.")
        return

    if action == "settings":
        await query.edit_message_text(
            f"⚙️ *Settings*\n\n`{link.get('title')}`\n\nOption select karo:",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=settings_keyboard(code, link),
        )
        return


async def settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    if not is_admin(query.from_user.id):
        await query.answer("Admin only", show_alert=True)
        return
    await query.answer()

    parts = data.split(":")
    if len(parts) < 3:
        return
    action = parts[1]
    code = parts[2]
    link = get_link(code)
    if not link:
        await query.edit_message_text("Link not found.")
        return

    if action == "autodel":
        current = int(link.get("auto_delete_sec") or 120)
        options = [60, 120, 300, 600, 1800]
        try:
            idx = options.index(current)
            new_val = options[(idx + 1) % len(options)]
        except ValueError:
            new_val = 120
        update_link(code, {"auto_delete_sec": new_val})
        link["auto_delete_sec"] = new_val
        await query.edit_message_text(
            f"⚙️ *Settings*\n\nAuto-delete ab *{new_val//60} min*",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=settings_keyboard(code, link),
        )
        return

    if action == "nosave":
        new_val = not link.get("prevent_forward", False)
        update_link(code, {"prevent_forward": new_val})
        link["prevent_forward"] = new_val
        await query.edit_message_text(
            f"⚙️ *Settings*\n\n`{link.get('title')}`",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=settings_keyboard(code, link),
        )
        return

    if action == "password":
        if link.get("password"):
            update_link(code, {"password": None})
            link["password"] = None
            await query.answer("Password hata diya", show_alert=True)
            await query.edit_message_text(
                f"⚙️ *Settings*\n\n`{link.get('title')}`",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=settings_keyboard(code, link),
            )
        else:
            context.user_data["pwd_code"] = code
            await query.edit_message_text(
                "🔑 *Set password*\n\nSend a 4–32 character password\n(or /cancel)",
                parse_mode=ParseMode.MARKDOWN,
            )
            return WAITING_PASSWORD
        return

    if action == "reset":
        update_link(
            code,
            {
                "password": None,
                "expires_at": None,
                "max_people": None,
                "auto_delete_sec": DELETE_AFTER_SEC,
                "prevent_forward": False,
                "paused": False,
            },
        )
        link = get_link(code) or link
        await query.answer("Reset done", show_alert=True)
        await query.edit_message_text(
            f"⚙️ *Settings*\n\n`{link.get('title')}`\n\n_Reset ho gaya_",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=settings_keyboard(code, link),
        )
        return

    if action in ("expires", "people"):
        await query.answer("Ye option jaldi full support mein aayega.", show_alert=True)
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = (update.message.text or "").strip()

    # Password check for normal users
    if context.user_data.get("awaiting_password"):
        code = context.user_data.get("pending_code")
        link = get_link(code) if code else None
        if not link:
            await update.message.reply_text("Session expire. Link dobara open karo.")
            context.user_data.pop("awaiting_password", None)
            return
        if text == link.get("password"):
            context.user_data.pop("awaiting_password", None)
            context.user_data.pop("pending_code", None)
            if FORCE_CHANNELS:
                missing = await check_joins(context.bot, user_id)
                if missing:
                    context.user_data["pending_code"] = code
                    await update.message.reply_text(
                        "🔐 Ab channels join karo:",
                        reply_markup=join_keyboard(),
                    )
                    return
            await deliver_files(context, update.effective_chat.id, link, user_id)
        else:
            await update.message.reply_text("❌ Wrong password. Try again.")
        return

    # Bottom reply-keyboard menu (admin)
    if is_admin(user_id):
        if text in ("📁 My Links", "My Links"):
            return await mylinks_cmd(update, context)
        if text in ("➕ New Link", "New Link"):
            return await new_cmd(update, context)
        if text in ("📊 Stats", "Stats"):
            return await stats_cmd(update, context)
        if text in ("❓ Help", "Help"):
            return await help_cmd(update, context)

    if not is_admin(user_id):
        return

    # Rename
    if context.user_data.get("rename_code"):
        code = context.user_data.pop("rename_code")
        new_title = text[:80]
        if new_title:
            update_link(code, {"title": new_title})
            link = get_link(code)
            await update.message.reply_text(
                f"✅ Rename ho gaya: `{new_title}`",
                parse_mode=ParseMode.MARKDOWN,
            )
            if link:
                await send_management_panel(context.bot, update.effective_chat.id, code, link)
        return

    # Password set (admin)
    if context.user_data.get("pwd_code"):
        code = context.user_data.pop("pwd_code")
        if 4 <= len(text) <= 32:
            update_link(code, {"password": text})
            await update.message.reply_text("✅ Password set ho gaya.")
            link = get_link(code)
            if link:
                await send_management_panel(context.bot, update.effective_chat.id, code, link)
        else:
            await update.message.reply_text("Password 4 se 32 characters ka hona chahiye.")
        return


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    if update.callback_query:
        await update.callback_query.edit_message_text("❌ Cancelled.")
    else:
        await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END


def _owner_home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("＋  New Files → Link", callback_data="start_collect")],
            [
                InlineKeyboardButton("📊  Stats", callback_data="owner_stats"),
                InlineKeyboardButton("🔗  My Links", callback_data="owner_mylinks"),
            ],
            [InlineKeyboardButton("📢  Force Channels", callback_data="owner_fchannels")],
        ]
    )


async def _safe_edit(query, text: str, reply_markup=None):
    """Edit callback message; fall back to plain text if parse fails."""
    try:
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception as e1:
        logger.warning(f"edit HTML failed: {e1}")
        try:
            # strip simple tags for plain fallback
            plain = (
                text.replace("<b>", "")
                .replace("</b>", "")
                .replace("<code>", "")
                .replace("</code>", "")
                .replace("<i>", "")
                .replace("</i>", "")
            )
            await query.edit_message_text(plain, reply_markup=reply_markup)
        except Exception as e2:
            logger.warning(f"edit plain failed: {e2}")
            try:
                await query.answer("Could not update message", show_alert=False)
            except Exception:
                pass


async def owner_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner panel: stats, mylinks, force-channels, home."""
    query = update.callback_query
    data = query.data or ""
    user = query.from_user
    try:
        await query.answer()
    except Exception:
        pass

    if not is_admin(user.id):
        return

    back_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("← Back", callback_data="owner_home")]]
    )

    if data == "owner_stats":
        total_links = 0
        total_users = 0
        clusters = []
        if not _mongo_clients:
            clusters.append("No MongoDB connected")
        for label, client, db in _mongo_clients:
            try:
                n = db.links.count_documents({})
                u = db.users.count_documents({})
                total_links += n
                total_users = max(total_users, u)
                clusters.append(f"• {label}: {n} links")
            except Exception as e:
                clusters.append(f"• {label}: error ({e})")
        text = (
            "📊 <b>Bot Stats</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"🔗 Total links: <b>{total_links}</b>\n"
            f"👥 Tracked users: <b>{total_users}</b>\n"
            f"🗄 Clusters: <b>{len(_mongo_clients)}</b>\n"
            f"📢 Force channels: <b>{len(get_force_channels())}</b>\n\n"
            + "\n".join(clusters)
        )
        await _safe_edit(query, text, back_kb)
        return

    if data == "owner_mylinks":
        # Show last few links inline for premium feel
        lines = ["🔗 <b>Recent Links</b>\n━━━━━━━━━━━━━━━━\n"]
        found = 0
        for label, client, db in _mongo_clients:
            try:
                cursor = db.links.find({}).sort("created_at", -1).limit(8)
                for doc in cursor:
                    found += 1
                    title = (doc.get("title") or doc.get("code") or "?")[:40]
                    code = doc.get("code") or ""
                    nfiles = len(doc.get("files") or [])
                    lines.append(f"• <code>{title}</code> — {nfiles} files")
                    if found >= 8:
                        break
            except Exception:
                continue
            if found >= 8:
                break
        if found == 0:
            lines.append("No links yet. Send files to create one.")
        else:
            lines.append("\nFull list: /mylinks")
        await _safe_edit(query, "\n".join(lines), back_kb)
        return

    if data == "owner_home":
        name = user.first_name or "Owner"
        # Avoid markdown breakage from special characters in name
        safe_name = (
            str(name)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        text = (
            "✨ <b>SKxLinks Control</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"👋 Welcome back, <b>{safe_name}</b>!\n\n"
            "📁 Send files → get a permanent share link.\n"
            "🔐 Manage force-join, limits & delivery.\n\n"
            "👇 Choose an action below."
        )
        await _safe_edit(query, text, _owner_home_kb())
        return

    if data == "owner_fchannels":
        chs = get_force_channels()
        lines = ["📢 <b>Force Join Channels</b>\n━━━━━━━━━━━━━━━━\n"]
        if not chs:
            lines.append("<i>None set — users can open links freely.</i>\n")
        for i, c in enumerate(chs, 1):
            title = c.get("title") or c.get("username") or "?"
            uname = c.get("username") or "?"
            lines.append(f"{i}. <b>{title}</b> — @{uname}")
        lines.append(
            "\n<b>Add:</b> /addchannel username Title\n"
            "<b>Remove:</b> /removechannel username\n"
            "Bot must be <b>Admin</b> in each channel."
        )
        await _safe_edit(query, "\n".join(lines), back_kb)
        return


async def add_channel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /addchannel username [Title]\nExample: /addchannel The_Sk08 THE SK08")
        return
    uname = context.args[0].lstrip("@")
    title = " ".join(context.args[1:]) if len(context.args) > 1 else uname
    chs = list(get_force_channels())
    if any((c.get("username") or "").lower() == uname.lower() for c in chs):
        await update.message.reply_text("Already added.")
        return
    ch = {"username": uname, "url": f"https://t.me/{uname}", "title": title, "chat_id": None}
    try:
        chat = await context.bot.get_chat(f"@{uname}")
        ch["chat_id"] = chat.id
    except Exception as e:
        await update.message.reply_text(f"⚠️ Could not resolve @{uname}: {e}\nStill saving username.")
    chs.append(ch)
    set_force_channels(chs)
    await update.message.reply_text(f"✅ Added force channel: @{uname} ({title})")


async def remove_channel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /removechannel username")
        return
    uname = context.args[0].lstrip("@").lower()
    chs = [c for c in get_force_channels() if (c.get("username") or "").lower() != uname]
    set_force_channels(chs)
    await update.message.reply_text(f"✅ Removed @{uname} if it existed.")


# ================== FLASK ==================
flask_app = Flask(__name__)


@flask_app.route("/")
def home():
    return "SKxLinks File-to-Link Bot is Alive ✅", 200


@flask_app.route("/health")
def health():
    return "OK", 200


@flask_app.route("/api/link/<code>")
def api_link(code):
    """Public metadata for Cloudflare Worker landing page."""
    from flask import jsonify
    link = get_link(code)
    if not link:
        return jsonify({"ok": False, "error": "not_found"}), 404
    if link.get("paused"):
        return jsonify({"ok": False, "error": "paused"}), 403
    files = link.get("files") or []
    total_size = sum(int(f.get("file_size") or 0) for f in files)
    return jsonify(
        {
            "ok": True,
            "code": code,
            "title": link.get("title") or code,
            "files_count": len(files),
            "total_size": total_size,
            "opens": link.get("opens") or 0,
            "deep_link": deep_link(code),
            "bot_username": BOT_USERNAME,
            "owner": OWNER_USERNAME,
            "channels": [
                {"title": c.get("title"), "url": c.get("url") or f"https://t.me/{c.get('username')}"}
                for c in FORCE_CHANNELS
            ],
        }
    )


def run_flask():
    flask_app.run(host="0.0.0.0", port=PORT, threaded=True, use_reloader=False)


# ================== MAIN ==================
def main():
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("❌ Set BOT_TOKEN")
        return

    # Event loop fix for Render
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("loop closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    init_mongo()
    Thread(target=run_flask, daemon=True).start()
    print(f"✅ Flask on {PORT}")

    async def post_init(application: Application):
        load_force_channels_from_db()
        await resolve_force_channel_ids(application.bot)
        await application.bot.set_my_commands(
            [
                BotCommand("start", "Start bot"),
                BotCommand("new", "New files → link"),
                BotCommand("mylinks", "My recent links"),
                BotCommand("stats", "Bot stats"),
                BotCommand("help", "Help"),
                BotCommand("cancel", "Cancel current"),
            ]
        )
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        clusters = len(_mongo_clients)
        nch = len(get_force_channels())
        await notify_status(
            application.bot,
            f"✦ *SKxLinks Online*\n"
            f"━━━━━━━━━━━━━━━━\n\n"
            f"Time · `{ts}`\n"
            f"Clusters · *{clusters}*\n"
            f"Force channels · *{nch}*\n\n"
            "_Service is live._",
        )

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("new", new_cmd),
            CallbackQueryHandler(collect_callback, pattern="^start_collect$"),
        ],
        states={
            COLLECTING_FILES: [
                MessageHandler(
                    (filters.VIDEO | filters.Document.ALL | filters.PHOTO | filters.AUDIO)
                    & filters.ChatType.PRIVATE,
                    collect_file,
                ),
                CallbackQueryHandler(
                    collect_callback, pattern="^(done_files|clear_files|cancel_collect)$"
                ),
            ],
            WAITING_RENAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler),
                CommandHandler("cancel", cancel),
            ],
            WAITING_PASSWORD: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler),
                CommandHandler("cancel", cancel),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("mylinks", mylinks_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("broadcast", broadcast_cmd))
    app.add_handler(CommandHandler("addadmin", add_admin_cmd))
    app.add_handler(CommandHandler("removeadmin", remove_admin_cmd))
    app.add_handler(CommandHandler("migrate_storage", migrate_storage_cmd))
    app.add_handler(CommandHandler("addchannel", add_channel_cmd))
    app.add_handler(CommandHandler("removechannel", remove_channel_cmd))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(check_join_callback, pattern="^check_join$"))
    # Must be global: Done button often pressed outside ConversationHandler state
    app.add_handler(
        CallbackQueryHandler(
            collect_callback,
            pattern="^(done_files|clear_files|cancel_collect|start_collect)$",
        )
    )
    app.add_handler(CallbackQueryHandler(mgmt_callback, pattern="^m:"))
    app.add_handler(CallbackQueryHandler(settings_callback, pattern="^s:"))
    app.add_handler(CallbackQueryHandler(owner_callback, pattern="^owner_"))
    app.add_handler(conv)
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, text_handler)
    )

    async def direct_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not is_admin(update.effective_user.id):
            return
        if context.user_data.get("files") is None:
            context.user_data["files"] = []
        return await collect_file(update, context)

    app.add_handler(
        MessageHandler(
            (filters.VIDEO | filters.Document.ALL | filters.PHOTO | filters.AUDIO)
            & filters.ChatType.PRIVATE,
            direct_file,
        )
    )

    # Force-join leave detection
    app.add_handler(ChatMemberHandler(on_chat_member_update, ChatMemberHandler.CHAT_MEMBER))

    # ---------- Graceful offline on SIGTERM / SIGINT (Render suspend) ----------
    def _shutdown_handler(signum, frame):
        logger.info(f"Received signal {signum}; sending offline notification...")
        try:
            # Best-effort sync path using the bot token via HTTP if loop is dying
            import httpx
            targets = [OWNER_ID]
            if LOG_CHANNEL:
                try:
                    targets.append(int(LOG_CHANNEL))
                except Exception:
                    pass
            for chat_id in targets:
                try:
                    httpx.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                        json={"chat_id": chat_id, "text": "🔴 SKxLinks is going offline"},
                        timeout=5.0,
                    )
                except Exception:
                    pass
        except Exception as e:
            logger.warning(f"Offline notify on signal failed: {e}")
        # Let process exit
        os._exit(0)

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _shutdown_handler)
        except Exception:
            pass

    print("✅ SKxLinks File-to-Link Bot starting...")
    try:
        app.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt — offline notify")
        _shutdown_handler(signal.SIGINT, None)


if __name__ == "__main__":
    main()
