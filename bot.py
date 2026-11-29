"""
SKxLinks - Clean File to Link Bot
Upload files → Get shareable link → Manage with professional panel
"""

import os
import re
import json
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
    LabeledPrice,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    PreCheckoutQueryHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ParseMode, ChatMemberStatus

# ================== CONFIG ==================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
OWNER_ID = int(os.environ.get("OWNER_ID", "8723278238"))
BOT_USERNAME = os.environ.get("BOT_USERNAME", "SKxLinksBot")
PORT = int(os.environ.get("PORT", 8080))
DELETE_AFTER_SEC = 120  # default 2 minutes

# Force join channels (leave empty list to disable)
FORCE_CHANNELS = [
    {"username": "The_Sk08", "url": "https://t.me/The_Sk08", "title": "THE SK08"},
    {"username": "Movielink_08", "url": "https://t.me/Movielink_08", "title": "MOVIE LINKS"},
]

# Conversation states
COLLECTING_FILES = 1
WAITING_RENAME = 2
WAITING_PASSWORD = 3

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


# ================== MONGO ==================
_mongo_clients = []


def _collect_mongo_uris():
    uris = []
    single = os.environ.get("MONGO_URI") or os.environ.get("MONGODB_URI")
    if single:
        uris.append(("URI_1", single.strip()))
    for i in range(1, 6):
        u = os.environ.get(f"MONGO_URI_{i}")
        if u and u.strip():
            uris.append((f"URI_{i}", u.strip()))
    # dedupe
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
            client = MongoClient(uri, serverSelectionTimeoutMS=12000, connectTimeoutMS=12000)
            client.admin.command("ping")
            db = client["skxlinks"]
            db.links.create_index("code", unique=True)
            _mongo_clients.append((label, client, db))
            logger.info(f"Mongo connected: {label}")
        except Exception as e:
            logger.warning(f"Mongo failed {label}: {e}")
    if not _mongo_clients:
        logger.error("No MongoDB connected. Set MONGO_URI")


def mongo_ready() -> bool:
    return len(_mongo_clients) > 0


def gen_code(n: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def save_link(doc: dict) -> str:
    if not _mongo_clients:
        raise RuntimeError("MongoDB not configured")
    code = gen_code(10)
    for _ in range(8):
        exists = False
        for _, _, db in _mongo_clients:
            if db.links.find_one({"code": code}):
                exists = True
                break
        if not exists:
            break
        code = gen_code(10)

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

    for label, _, db in _mongo_clients:
        try:
            db.links.insert_one(doc)
            logger.info(f"Link {code} saved on {label}")
            return code
        except Exception as e:
            logger.warning(f"Save failed {label}: {e}")
    raise RuntimeError("Failed to save link")


def get_link(code: str):
    if not code:
        return None
    code = code.strip()
    for label, _, db in _mongo_clients:
        try:
            doc = db.links.find_one({"code": code})
            if doc:
                doc.pop("_id", None)
                doc["_mongo_label"] = label
                return doc
        except Exception as e:
            logger.warning(f"Read {label}: {e}")
    return None


def update_link(code: str, updates: dict) -> bool:
    for _, _, db in _mongo_clients:
        try:
            res = db.links.update_one({"code": code}, {"$set": updates})
            if res.matched_count:
                return True
        except Exception as e:
            logger.warning(f"Update failed: {e}")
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
    if user_id not in unique:
        unique.append(user_id)
    update_link(code, {"opens": opens, "unique_openers": unique[-300:]})


def deep_link(code: str) -> str:
    return f"https://t.me/{BOT_USERNAME}?start={code}"


# ================== FORCE JOIN ==================
async def check_joins(bot, user_id: int) -> list:
    missing = []
    for ch in FORCE_CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id=f"@{ch['username']}", user_id=user_id)
            if member.status in (
                ChatMemberStatus.LEFT,
                ChatMemberStatus.BANNED,
                "left",
                "kicked",
            ):
                missing.append(ch)
        except Exception:
            missing.append(ch)
    return missing


def join_keyboard():
    buttons = []
    for ch in FORCE_CHANNELS:
        buttons.append([InlineKeyboardButton(f"📢 Join {ch['title']}", url=ch["url"])])
    buttons.append([InlineKeyboardButton("✅ I Joined — Check Again", callback_data="check_join")])
    return InlineKeyboardMarkup(buttons)


# ================== FILE HELPERS ==================
def extract_file(message) -> dict | None:
    """Extract file info from message (video, document, audio, photo as document)."""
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
        # take largest photo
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
    paused = (link or {}).get("paused", False)
    pause_btn = "▶️ Resume" if paused else "⏸ Pause"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📤 Share", callback_data=f"m:share:{code}"),
                InlineKeyboardButton("📋 Copy Link", callback_data=f"m:copy:{code}"),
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
            [InlineKeyboardButton("← Close", callback_data="m:close")],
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
    status = "⏸ Paused" if link.get("paused") else "✅ Active"
    text = (
        f"🔗 *YOUR LINK*\n\n"
        f"📦 `{title}`\n"
        f"*{files_count} files* · 👥 *{unique}* people · 👁 *{opens}* opens\n"
        f"Status: {status}\n\n"
        f"`{deep_link(code)}`\n\n"
        f"_Manage your link below_"
    )
    await bot.send_message(
        chat_id,
        text,
        parse_mode=ParseMode.MARKDOWN,
        disable_web_page_preview=True,
        reply_markup=mgmt_keyboard(code, link),
    )


# ================== COMMANDS ==================
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args

    # Deep link
    if args:
        code = args[0].strip()
        await handle_deep_link(update, context, code)
        return

    if is_admin(user.id):
        text = (
            "👋 *Welcome Admin*\n\n"
            "📁 *File to Link Bot*\n\n"
            "Bas files bhejo (video / document / photo)\n"
            "Multiple files bhej sakte ho.\n"
            "Jab ready ho to *Done* dabao → Link mil jaayega.\n\n"
            "Commands:\n"
            "/new — Nayi files collect karo\n"
            "/mylinks — Apne links dekho\n"
            "/help — Help"
        )
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("📁 New Files → Link", callback_data="start_collect")]]
        )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=kb)
    else:
        text = (
            "👋 *Welcome to SKxLinks*\n\n"
            "Yahan se share kiye gaye links open karo.\n"
            "Link ke through files milengi.\n\n"
            "Agar aapke paas koi link hai to uspe click karke start karo."
        )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Sirf shared links open karo.")
        return
    text = (
        "*SKxLinks — Help*\n\n"
        "1. `/new` ya files seedha bhejo\n"
        "2. Saari files bhejo\n"
        "3. *Done — Generate Link* dabao\n"
        "4. Link mil jaayega + Management Panel\n\n"
        "*Management Panel se:*\n"
        "• Stats dekho\n"
        "• Rename karo\n"
        "• Pause / Delete karo\n"
        "• Auto-delete time, Password, Expires set karo\n\n"
        "/mylinks — apne saare links\n"
        "/addadmin <id> — naya admin\n"
        "/broadcast — message bhejo"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    context.user_data["files"] = []
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Done — Generate Link", callback_data="done_files")],
            [InlineKeyboardButton("🗑 Clear", callback_data="clear_files")],
            [InlineKeyboardButton("❌ Cancel", callback_data="cancel_collect")],
        ]
    )
    msg = await update.message.reply_text(
        "📁 *Files Collect Mode*\n\n"
        "Ab files bhejo (video, document, photo, audio)\n"
        "Multiple files bhej sakte ho.\n\n"
        "Jab sab files aa jaayein to *Done — Generate Link* dabao.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb,
    )
    context.user_data["collect_msg_id"] = msg.message_id
    return COLLECTING_FILES


async def mylinks_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    # Simple: show last 10 links of this admin
    user_id = update.effective_user.id
    links = []
    for _, _, db in _mongo_clients:
        try:
            cursor = db.links.find({"created_by": user_id}).sort("created_at", -1).limit(10)
            for doc in cursor:
                doc.pop("_id", None)
                links.append(doc)
            break
        except Exception:
            pass
    if not links:
        await update.message.reply_text("Abhi koi link nahi banaya.")
        return
    text = "*Your Recent Links*\n\n"
    buttons = []
    for link in links[:8]:
        title = (link.get("title") or link["code"])[:30]
        opens = link.get("opens") or 0
        text += f"• `{title}` — 👁 {opens}\n"
        buttons.append(
            [InlineKeyboardButton(f"📦 {title}", callback_data=f"m:panel:{link['code']}")]
        )
    await update.message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, reply_markup=InlineKeyboardMarkup(buttons)
    )


# ================== COLLECT FILES ==================
async def collect_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    f = extract_file(update.message)
    if not f:
        await update.message.reply_text("Sirf video / document / photo / audio bhejo.")
        return COLLECTING_FILES

    files = context.user_data.setdefault("files", [])
    files.append(f)
    count = len(files)
    name = f.get("file_name") or "file"
    size = human_size(f.get("file_size"))

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Done — Generate Link", callback_data="done_files")],
            [InlineKeyboardButton("🗑 Clear All", callback_data="clear_files")],
            [InlineKeyboardButton("❌ Cancel", callback_data="cancel_collect")],
        ]
    )
    await update.message.reply_text(
        f"✅ Added ({count})\n`{name}` {size}",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb,
    )
    return COLLECTING_FILES


async def collect_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = query.message.chat_id

    if data == "cancel_collect":
        context.user_data.pop("files", None)
        await query.edit_message_text("❌ Cancelled.")
        return ConversationHandler.END

    if data == "clear_files":
        context.user_data["files"] = []
        await query.edit_message_text(
            "🗑 Cleared.\nAb files bhejo.",
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Done — Generate Link", callback_data="done_files")],
                    [InlineKeyboardButton("❌ Cancel", callback_data="cancel_collect")],
                ]
            ),
        )
        return COLLECTING_FILES

    if data == "start_collect":
        context.user_data["files"] = []
        await query.edit_message_text(
            "📁 *Files Collect Mode*\n\nFiles bhejo. Jab ready ho to Done dabao.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Done — Generate Link", callback_data="done_files")],
                    [InlineKeyboardButton("❌ Cancel", callback_data="cancel_collect")],
                ]
            ),
        )
        return COLLECTING_FILES

    if data == "done_files":
        files = context.user_data.get("files") or []
        if not files:
            await query.answer("Pehle files bhejo!", show_alert=True)
            return COLLECTING_FILES
        if not mongo_ready():
            await query.edit_message_text("⚠️ MongoDB connected nahi hai. MONGO_URI set karo.")
            return ConversationHandler.END

        await query.edit_message_text(f"⏳ {len(files)} files save ho rahi hain...")

        # Make title from first file
        title = files[0].get("file_name") or f"Files ({len(files)})"
        if len(title) > 50:
            title = title[:47] + "..."

        doc = {
            "title": title,
            "files": files,
            "created_by": query.from_user.id,
        }
        try:
            code = save_link(doc)
        except Exception as e:
            await context.bot.send_message(chat_id, f"⚠️ Save failed: {e}")
            return ConversationHandler.END

        context.user_data.pop("files", None)
        link = get_link(code)
        await send_management_panel(context.bot, chat_id, code, link or doc)
        return ConversationHandler.END

    return COLLECTING_FILES


# ================== DEEP LINK DELIVERY ==================
async def handle_deep_link(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str):
    user = update.effective_user
    chat_id = update.effective_chat.id
    msg = update.effective_message

    link = get_link(code)
    if not link:
        await msg.reply_text("❌ Link invalid ya delete ho chuka hai.")
        return

    # Check expired
    if link.get("expires_at"):
        try:
            exp = datetime.fromisoformat(link["expires_at"].replace("Z", "+00:00"))
            if datetime.now(timezone.utc) > exp:
                await msg.reply_text("⏳ Ye link expire ho chuka hai.")
                return
        except Exception:
            pass

    if link.get("paused"):
        await msg.reply_text("⏸ Ye link abhi paused hai. Baad mein try karo.")
        return

    # Max people check
    if link.get("max_people"):
        unique = len(link.get("unique_openers") or [])
        if unique >= int(link["max_people"]) and user.id not in (link.get("unique_openers") or []):
            await msg.reply_text("👥 Is link ki limit pure ho gayi hai.")
            return

    # Password (simple: store in context and ask)
    if link.get("password"):
        context.user_data["pending_code"] = code
        context.user_data["awaiting_password"] = True
        await msg.reply_text("🔑 Ye link password protected hai.\nPassword bhejo:")
        return

    # Force join
    if FORCE_CHANNELS:
        missing = await check_joins(context.bot, user.id)
        if missing:
            context.user_data["pending_code"] = code
            names = ", ".join(c["title"] for c in missing)
            await msg.reply_text(
                f"🔐 *Access Locked*\n\nPehle ye channels join karo:\n➡️ {names}\n\n"
                "Join karke neeche button dabao.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=join_keyboard(),
            )
            return

    await deliver_files(context, chat_id, link, user.id)


async def check_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    code = context.user_data.get("pending_code")
    if not code:
        await query.edit_message_text("Session expire. Link dobara open karo.")
        return
    missing = await check_joins(context.bot, query.from_user.id)
    if missing:
        await query.answer("Abhi bhi channels join nahi hue!", show_alert=True)
        return
    link = get_link(code)
    if not link:
        await query.edit_message_text("Link invalid.")
        return
    await query.edit_message_text("✅ Verified! Files bhej raha hoon...")
    await deliver_files(context, query.message.chat_id, link, query.from_user.id)


async def deliver_files(context, chat_id: int, link: dict, user_id: int):
    code = link.get("code")
    if code:
        increment_opens(code, user_id)

    files = link.get("files") or []
    auto_sec = int(link.get("auto_delete_sec") or DELETE_AFTER_SEC)
    mins = max(1, auto_sec // 60)

    notice = await context.bot.send_message(
        chat_id,
        f"⏳ *{len(files)} file(s) aa rahi hain...*\n\n"
        f"⚠️ Ye messages *{mins} minute* baad auto-delete ho jaayenge.\n"
        "Jaldi forward / save kar lo.",
        parse_mode=ParseMode.MARKDOWN,
    )

    msg_ids = [notice.message_id]
    for i, f in enumerate(files, 1):
        try:
            caption = f"📁 {i}/{len(files)}"
            if f.get("caption"):
                caption += f"\n{f['caption']}"
            if f["type"] == "video":
                m = await context.bot.send_video(
                    chat_id, video=f["file_id"], caption=caption[:1024], supports_streaming=True
                )
            elif f["type"] == "document":
                m = await context.bot.send_document(
                    chat_id, document=f["file_id"], caption=caption[:1024]
                )
            elif f["type"] == "audio":
                m = await context.bot.send_audio(
                    chat_id, audio=f["file_id"], caption=caption[:1024]
                )
            elif f["type"] == "photo":
                m = await context.bot.send_photo(
                    chat_id, photo=f["file_id"], caption=caption[:1024]
                )
            else:
                m = await context.bot.send_document(
                    chat_id, document=f["file_id"], caption=caption[:1024]
                )
            msg_ids.append(m.message_id)
            await asyncio.sleep(0.2)
        except Exception as e:
            logger.warning(f"Send file {i}: {e}")

    warn = await context.bot.send_message(
        chat_id,
        f"🗑 *Auto-delete in {mins} min*\nForward / save kar lo.",
        parse_mode=ParseMode.MARKDOWN,
    )
    msg_ids.append(warn.message_id)

    # Schedule delete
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
            await query.edit_message_text("Link nahi mila.")
            return
        title = link.get("title") or code
        files_count = len(link.get("files") or [])
        opens = link.get("opens") or 0
        unique = len(link.get("unique_openers") or [])
        status = "⏸ Paused" if link.get("paused") else "✅ Active"
        text = (
            f"🔗 *YOUR LINK*\n\n"
            f"📦 `{title}`\n"
            f"*{files_count} files* · 👥 *{unique}* people · 👁 *{opens}* opens\n"
            f"Status: {status}\n\n"
            f"`{deep_link(code)}`\n\n"
            f"_Manage your link below_"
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
        await query.edit_message_text("Link nahi mila ya delete ho gaya.")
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
        status = "⏸ Paused" if link.get("paused") else "✅ Active"
        auto = int((link.get("auto_delete_sec") or 120) // 60)
        await query.edit_message_text(
            f"📊 *Stats*\n\n"
            f"📦 `{link.get('title')}`\n\n"
            f"👁 Total opens: *{opens}*\n"
            f"👥 Unique people: *{unique}*\n"
            f"📅 Created: `{created}`\n"
            f"Status: {status}\n"
            f"Auto-delete: *{auto} min*\n"
            f"Password: *{'Yes' if link.get('password') else 'No'}*",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("← Back", callback_data=f"m:panel:{code}")]]
            ),
        )
        return

    if action == "files":
        files = link.get("files") or []
        lines = [f"📁 *Files ({len(files)})*\n"]
        for i, f in enumerate(files[:20], 1):
            name = f.get("file_name") or f"File {i}"
            size = human_size(f.get("file_size"))
            lines.append(f"{i}. `{name[:40]}` {size}")
        if len(files) > 20:
            lines.append(f"\n... +{len(files)-20} more")
        await query.edit_message_text(
            "\n".join(lines),
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("← Back", callback_data=f"m:panel:{code}")]]
            ),
        )
        return

    if action == "rename":
        context.user_data["rename_code"] = code
        await query.edit_message_text(
            f"✏️ *Rename*\n\nCurrent: `{link.get('title')}`\n\nNaya title bhejo:",
            parse_mode=ParseMode.MARKDOWN,
        )
        return WAITING_RENAME

    if action == "pause":
        new_paused = not link.get("paused", False)
        update_link(code, {"paused": new_paused})
        link["paused"] = new_paused
        status = "⏸ Paused" if new_paused else "✅ Resumed"
        await query.answer(status, show_alert=True)
        # refresh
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
            f"_Manage your link below_"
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
        await query.edit_message_text("Link nahi mila.")
        return

    if action == "autodel":
        current = int(link.get("auto_delete_sec") or 120)
        options = [60, 120, 300, 600, 1800]  # 1,2,5,10,30 min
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
                "🔑 *Password set karo*\n\n4-32 characters ka password bhejo\n(ya /cancel)",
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
        await query.answer("Ye advanced option jaldi aa raha hai.", show_alert=True)
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle rename and password text input."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return

    # Rename
    if context.user_data.get("rename_code"):
        code = context.user_data.pop("rename_code")
        new_title = (update.message.text or "").strip()[:80]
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

    # Password set
    if context.user_data.get("pwd_code"):
        code = context.user_data.pop("pwd_code")
        pwd = (update.message.text or "").strip()
        if 4 <= len(pwd) <= 32:
            update_link(code, {"password": pwd})
            await update.message.reply_text("✅ Password set ho gaya.")
            link = get_link(code)
            if link:
                await send_management_panel(context.bot, update.effective_chat.id, code, link)
        else:
            await update.message.reply_text("Password 4 se 32 characters ka hona chahiye.")
        return

    # Password check for users
    if context.user_data.get("awaiting_password"):
        code = context.user_data.get("pending_code")
        link = get_link(code) if code else None
        if not link:
            await update.message.reply_text("Session expire. Link dobara open karo.")
            context.user_data.pop("awaiting_password", None)
            return
        if (update.message.text or "").strip() == link.get("password"):
            context.user_data.pop("awaiting_password", None)
            context.user_data.pop("pending_code", None)
            # continue to force join or deliver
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
            await update.message.reply_text("❌ Galat password. Dobara try karo.")
        return


# ================== ADMIN EXTRA ==================
async def add_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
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


async def broadcast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    if not context.args:
        await update.message.reply_text("Usage: /broadcast <message>")
        return
    text = " ".join(context.args)
    # Simple: we don't store all users heavily, skip full broadcast for cleanliness
    await update.message.reply_text(
        "Broadcast feature lightweight mode mein hai. "
        "Zarurat pade to baad mein full user tracking add kar sakte hain."
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    if update.callback_query:
        await update.callback_query.edit_message_text("❌ Cancelled.")
    else:
        await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END


# ================== FLASK ==================
flask_app = Flask(__name__)


@flask_app.route("/")
def home():
    return "SKxLinks File-to-Link Bot is Alive ✅", 200


@flask_app.route("/health")
def health():
    return "OK", 200


def run_flask():
    flask_app.run(host="0.0.0.0", port=PORT, threaded=True, use_reloader=False)


# ================== MAIN ==================
def main():
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("❌ Set BOT_TOKEN")
        return

    # Fix event loop for Render / Python 3.10+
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

    async def post_init(app: Application):
        await app.bot.set_my_commands(
            [
                BotCommand("start", "Start bot"),
                BotCommand("new", "New files → link"),
                BotCommand("mylinks", "My recent links"),
                BotCommand("help", "Help"),
                BotCommand("cancel", "Cancel current"),
            ]
        )
        try:
            await app.bot.send_message(
                OWNER_ID,
                "🟢 *SKxLinks is Online*\n\nFile-to-Link bot started / recovered.",
                parse_mode=ParseMode.MARKDOWN,
            )
        except Exception as e:
            logger.warning(f"Owner notify: {e}")

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    # Collect conversation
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
                CallbackQueryHandler(collect_callback, pattern="^(done_files|clear_files|cancel_collect)$"),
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
    app.add_handler(CommandHandler("addadmin", add_admin))
    app.add_handler(CommandHandler("broadcast", broadcast_cmd))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(check_join_callback, pattern="^check_join$"))
    app.add_handler(CallbackQueryHandler(mgmt_callback, pattern="^m:"))
    app.add_handler(CallbackQueryHandler(settings_callback, pattern="^s:"))
    app.add_handler(conv)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, text_handler))

    # Direct file send also starts collecting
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

    print("✅ SKxLinks File-to-Link Bot starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
