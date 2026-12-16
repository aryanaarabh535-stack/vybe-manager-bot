"""
Locks: admins can forbid certain message types (links, media, stickers,
forwards, etc). Enforced by a single message-handler that runs for every
non-command message in a group.

Also hosts the antiflood check, since both run on every incoming message.
"""
from __future__ import annotations

from datetime import datetime, timezone

from telegram import Message, Update
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.modules.admin import NO_PERMS
from vybe.modules.adminlog import log_action
from vybe.modules.helpers import is_user_admin

LOCK_TYPES = [
    "url", "photo", "video", "sticker", "animation", "voice", "video_note",
    "document", "forward", "game", "poll", "contact", "location",
]


def _message_lock_type(message: Message) -> list[str]:
    hits = []
    if message.entities:
        for ent in message.entities:
            if ent.type in ("url", "text_link"):
                hits.append("url")
                break
    if message.photo:
        hits.append("photo")
    if message.video:
        hits.append("video")
    if message.sticker:
        hits.append("sticker")
    if message.animation:
        hits.append("animation")
    if message.voice:
        hits.append("voice")
    if message.video_note:
        hits.append("video_note")
    if message.document:
        hits.append("document")
    if message.forward_origin:
        hits.append("forward")
    if message.game:
        hits.append("game")
    if message.poll:
        hits.append("poll")
    if message.contact:
        hits.append("contact")
    if message.location:
        hits.append("location")
    return hits


async def lock_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text(
            "Usage: /lock <type>\nAvailable: " + ", ".join(LOCK_TYPES)
        )
        return
    kind = context.args[0].lower()
    if kind not in LOCK_TYPES:
        await update.effective_message.reply_text("Unknown lock type. Try /locktypes.")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        current = set(filter(None, (db_chat.locks or "").split(",")))
        current.add(kind)
        db_chat.locks = ",".join(sorted(current))
    await update.effective_message.reply_text(f"🔒 Locked {kind}.")
    await log_action(context, chat.id, "lock", update.effective_user.id, None, kind)


async def unlock_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /unlock <type>")
        return
    kind = context.args[0].lower()
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        current = set(filter(None, (db_chat.locks or "").split(",")))
        current.discard(kind)
        db_chat.locks = ",".join(sorted(current))
    await update.effective_message.reply_text(f"🔓 Unlocked {kind}.")
    await log_action(context, chat.id, "unlock", update.effective_user.id, None, kind)


async def locks_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        current = sorted(filter(None, (db_chat.locks or "").split(",")))
    if not current:
        await update.effective_message.reply_text("No locks are active.")
    else:
        await update.effective_message.reply_text("Active locks:\n" + "\n".join(f"• {c}" for c in current))


async def locktypes_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text("Lockable types:\n" + ", ".join(LOCK_TYPES))


# ---------------------------------------------------------------- flood state

# chat_id -> user_id -> list[datetime] (very small in-memory window; fine for
# a single-process bot, and avoids hammering the DB on every message)
_flood_state: dict[int, dict[int, list[datetime]]] = {}


async def enforce_locks_and_flood(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Registered as a generic group-message handler, runs before anything else."""
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not message or not chat or not user or chat.type == "private":
        return
    if await is_user_admin(chat, user.id, context):
        return  # admins are exempt from locks and flood

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        locks = set(filter(None, (db_chat.locks or "").split(",")))
        flood_limit = db_chat.flood_limit
        flood_window = db_chat.flood_window_seconds
        flood_action = db_chat.flood_action

    # ---- locks ----
    if locks:
        hits = _message_lock_type(message)
        if any(h in locks for h in hits):
            try:
                await message.delete()
            except Exception:
                pass
            return  # don't also flood-count a message we just removed

    # ---- antiflood ----
    now = datetime.now(timezone.utc)
    chat_state = _flood_state.setdefault(chat.id, {})
    timestamps = chat_state.setdefault(user.id, [])
    timestamps.append(now)
    cutoff = now.timestamp() - flood_window
    chat_state[user.id] = [t for t in timestamps if t.timestamp() >= cutoff]

    if len(chat_state[user.id]) > flood_limit:
        chat_state[user.id] = []
        try:
            if flood_action == "ban":
                await context.bot.ban_chat_member(chat.id, user.id)
                verdict = "banned"
            elif flood_action == "kick":
                await context.bot.ban_chat_member(chat.id, user.id)
                await context.bot.unban_chat_member(chat.id, user.id)
                verdict = "kicked"
            else:
                await context.bot.restrict_chat_member(chat.id, user.id, permissions=NO_PERMS)
                verdict = "muted"
            await context.bot.send_message(
                chat.id, f"🌊 {user.first_name} was {verdict} for flooding the chat."
            )
        except Exception:
            pass


async def setflood_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text(
            "Usage: /setflood <number of messages> (0 to disable)"
        )
        return
    limit = int(context.args[0])
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.flood_limit = limit if limit > 0 else 999999
    await update.effective_message.reply_text(f"Antiflood limit set to {limit} messages.")


async def setfloodaction_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("mute", "kick", "ban"):
        await update.effective_message.reply_text("Usage: /setfloodaction <mute|kick|ban>")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.flood_action = context.args[0].lower()
    await update.effective_message.reply_text(f"Flood action set to {context.args[0].lower()}.")
