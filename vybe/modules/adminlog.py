"""
Admin action logging: every moderation event (ban/kick/mute/warn/promote/
lock/captcha failure/...) is recorded in the database and, if the group has
configured one, mirrored to a dedicated log channel.

Other modules call `log_action(...)` after they perform an action — it never
raises, so a missing/unreachable log channel can't break the calling command.
"""
from __future__ import annotations

from datetime import datetime, timezone

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import AdminActionLog
from vybe.modules.helpers import is_user_admin, mention_html

_ACTION_EMOJI = {
    "ban": "🔨", "tban": "🔨", "unban": "♻️", "kick": "👢",
    "mute": "🔇", "tmute": "🔇", "unmute": "🔊",
    "warn": "⚠️", "resetwarn": "✅",
    "promote": "⬆️", "demote": "⬇️",
    "lock": "🔒", "unlock": "🔓",
    "captcha_fail": "🤖", "captcha_pass": "✅",
    "fban": "🌐", "unfban": "🌐",
}


async def log_action(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    action: str,
    actor_id: int | None = None,
    target_id: int | None = None,
    detail: str = "",
):
    """Fire-and-forget: persists the log row, then best-effort mirrors it."""
    try:
        with get_session() as session:
            session.add(AdminActionLog(
                chat_id=chat_id, action=action, actor_id=actor_id,
                target_id=target_id, detail=detail,
            ))
            db_chat = get_or_create_chat(session, chat_id)
            log_chat_id = db_chat.log_chat_id
            chat_title = db_chat.title
    except Exception:
        return

    if not log_chat_id:
        return

    emoji = _ACTION_EMOJI.get(action, "📋")
    lines = [f"{emoji} <b>{action.upper()}</b> in {chat_title or chat_id}"]
    if actor_id:
        lines.append(f"By: {mention_html(actor_id, str(actor_id))}")
    if target_id:
        lines.append(f"Target: {mention_html(target_id, str(target_id))}")
    if detail:
        lines.append(detail)
    lines.append(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

    try:
        await context.bot.send_message(log_chat_id, "\n".join(lines), parse_mode=ParseMode.HTML)
    except Exception:
        # Channel deleted, bot kicked from it, etc. Don't crash the caller —
        # an admin can fix it with /setlog again.
        pass


async def setlog_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not await is_user_admin(chat, user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or not context.args[0].lstrip("-").isdigit():
        await update.effective_message.reply_text(
            "Usage: /setlog <channel id>\n"
            "Add me to your log channel as admin first, then run this in the group "
            "with the channel's numeric id (e.g. -1001234567890)."
        )
        return
    channel_id = int(context.args[0])
    try:
        test_msg = await context.bot.send_message(channel_id, f"✅ This channel is now the log channel for {chat.title or chat.id}.")
    except Exception as exc:
        await update.effective_message.reply_text(
            f"Couldn't send a message to that channel: {exc}\n"
            "Make sure I'm an admin there with permission to post messages."
        )
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.log_chat_id = channel_id
    await update.effective_message.reply_text("Log channel set. I'll mirror moderation actions there.")


async def unsetlog_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.log_chat_id = None
    await update.effective_message.reply_text("Log channel unset.")


async def logchannel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        log_chat_id = db_chat.log_chat_id
    if not log_chat_id:
        await update.effective_message.reply_text("No log channel is configured for this group.")
    else:
        await update.effective_message.reply_text(f"Log channel: <code>{log_chat_id}</code>", parse_mode=ParseMode.HTML)
