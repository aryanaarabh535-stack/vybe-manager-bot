"""
AFK system: /afk marks a user away (globally, across every group the bot is
in, same as Rose). Mentioning or replying to an AFK user tells the mentioner
they're away, with the reason and how long they've been gone. Sending any
message clears your own AFK status automatically.
"""
from __future__ import annotations

from datetime import datetime, timezone

from telegram import Update
from telegram.ext import ContextTypes

from vybe.database import get_session
from vybe.models import AfkStatus

# Avoid spamming the chat: remember the last (chat_id, mentioner_id, afk_user_id)
# notice we sent and don't repeat it for the same trio within this window.
_recent_notices: dict[tuple[int, int, int], datetime] = {}
_NOTICE_COOLDOWN_SECONDS = 30


def _humanize_delta(since: datetime) -> str:
    now = datetime.now(timezone.utc)
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    delta = now - since
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''} ago"


async def afk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    reason = " ".join(context.args) if context.args else ""
    with get_session() as session:
        existing = session.get(AfkStatus, user.id)
        if existing:
            existing.reason = reason
            existing.since = datetime.now(timezone.utc)
        else:
            session.add(AfkStatus(user_id=user.id, reason=reason, since=datetime.now(timezone.utc)))
    text = "You're now AFK"
    if reason:
        text += f": {reason}"
    await update.effective_message.reply_text(text)


async def check_afk(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs on every group text message: clears the sender's AFK, and warns
    about any AFK users mentioned or replied to."""
    message = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    if not message or not user or not chat:
        return

    # 1. Clear the sender's own AFK status, announce their return once.
    with get_session() as session:
        own = session.get(AfkStatus, user.id)
        if own:
            since = own.since
            session.delete(own)
            back_text = f"{user.first_name} is back online (was away {_humanize_delta(since)})."
        else:
            back_text = None
    if back_text:
        try:
            await message.reply_text(back_text)
        except Exception:
            pass
        return  # a returning user's own message doesn't also trigger a "they're AFK" notice

    # 2. Check if this message mentions or replies to an AFK user.
    afk_target_id = None
    afk_target_name = None

    if message.reply_to_message and message.reply_to_message.from_user:
        target = message.reply_to_message.from_user
        afk_target_id, afk_target_name = target.id, target.first_name

    if not afk_target_id and message.entities and message.text:
        for ent in message.entities:
            if ent.type == "text_mention" and ent.user:
                afk_target_id, afk_target_name = ent.user.id, ent.user.first_name
                break
            if ent.type == "mention":
                username = message.text[ent.offset + 1: ent.offset + ent.length]
                with get_session() as session:
                    from vybe.models import User as DbUser
                    row = session.query(DbUser).filter(DbUser.username == username).first()
                    if row:
                        afk_target_id, afk_target_name = row.user_id, row.first_name
                break

    if not afk_target_id or afk_target_id == user.id:
        return

    with get_session() as session:
        afk = session.get(AfkStatus, afk_target_id)
        if not afk:
            return
        reason, since = afk.reason, afk.since

    key = (chat.id, user.id, afk_target_id)
    now = datetime.now(timezone.utc)
    last = _recent_notices.get(key)
    if last and (now - last).total_seconds() < _NOTICE_COOLDOWN_SECONDS:
        return
    _recent_notices[key] = now

    text = f"{afk_target_name or 'That user'} is AFK ({_humanize_delta(since)})"
    if reason:
        text += f": {reason}"
    await message.reply_text(text)
