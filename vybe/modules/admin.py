"""
Core moderation: ban/unban/kick, mute/unmute, warn system, promote/demote,
purge, pin/unpin.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from telegram import ChatPermissions, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from vybe.config import DEFAULT_WARN_LIMIT
from vybe.database import get_or_create_chat, get_session
from vybe.models import Warn
from vybe.modules.adminlog import log_action
from vybe.modules.helpers import (
    is_bot_admin, is_user_admin, mention_html, resolve_target_user,
)

NO_PERMS = ChatPermissions(can_send_messages=False)
FULL_PERMS = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
)


async def _require_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    user = update.effective_user
    if not await is_user_admin(chat, user.id, context):
        await update.effective_message.reply_text("You need to be an admin to do that.")
        return False
    return True


async def _require_bot_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not await is_bot_admin(update.effective_chat, context):
        await update.effective_message.reply_text(
            "I need to be an admin myself to do that — promote me first."
        )
        return False
    return True


# ---------------------------------------------------------------- ban/kick

async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, reason = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text(
            "Reply to a user or give their @username/id to ban."
        )
        return
    if await is_user_admin(chat, target.id, context):
        await update.effective_message.reply_text("I'm not banning an admin.")
        return
    try:
        await context.bot.ban_chat_member(chat.id, target.id)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't ban: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"🔨 Banned {name}."
    if reason:
        text += f"\nReason: {reason}"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "ban", update.effective_user.id, target.id, reason or "")


async def tban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Temporary ban: /tban <user> <time e.g. 1h/30m/2d> [reason]"""
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, rest = await resolve_target_user(update, context)
    if not target or not rest:
        await update.effective_message.reply_text(
            "Usage: reply to a user with /tban <time e.g. 1h, 30m, 2d> [reason]"
        )
        return
    parts = rest.split(" ", 1)
    duration = _parse_duration(parts[0])
    reason = parts[1] if len(parts) > 1 else None
    if not duration:
        await update.effective_message.reply_text("Couldn't parse the duration, try e.g. 30m, 2h, 1d.")
        return
    until = datetime.now(timezone.utc) + duration
    try:
        await context.bot.ban_chat_member(chat.id, target.id, until_date=until)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't ban: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"🔨 Banned {name} for {parts[0]}."
    if reason:
        text += f"\nReason: {reason}"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "tban", update.effective_user.id, target.id, f"{parts[0]} — {reason or ''}".strip(" —"))


async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, _ = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to unban.")
        return
    try:
        await context.bot.unban_chat_member(chat.id, target.id, only_if_banned=True)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't unban: {exc}")
        return
    await update.effective_message.reply_text("Unbanned. They can rejoin.")
    await log_action(context, chat.id, "unban", update.effective_user.id, target.id)


async def kick_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, reason = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to kick.")
        return
    if await is_user_admin(chat, target.id, context):
        await update.effective_message.reply_text("I'm not kicking an admin.")
        return
    try:
        await context.bot.ban_chat_member(chat.id, target.id)
        await context.bot.unban_chat_member(chat.id, target.id)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't kick: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"👢 Kicked {name}."
    if reason:
        text += f"\nReason: {reason}"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "kick", update.effective_user.id, target.id, reason or "")


# ---------------------------------------------------------------- mute/unmute

async def mute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, reason = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to mute.")
        return
    if await is_user_admin(chat, target.id, context):
        await update.effective_message.reply_text("I'm not muting an admin.")
        return
    try:
        await context.bot.restrict_chat_member(chat.id, target.id, permissions=NO_PERMS)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't mute: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"🔇 Muted {name}."
    if reason:
        text += f"\nReason: {reason}"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "mute", update.effective_user.id, target.id, reason or "")


async def tmute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Temporary mute: /tmute <user> <time> [reason]"""
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, rest = await resolve_target_user(update, context)
    if not target or not rest:
        await update.effective_message.reply_text(
            "Usage: reply to a user with /tmute <time e.g. 30m, 2h, 1d> [reason]"
        )
        return
    parts = rest.split(" ", 1)
    duration = _parse_duration(parts[0])
    reason = parts[1] if len(parts) > 1 else None
    if not duration:
        await update.effective_message.reply_text("Couldn't parse the duration, try e.g. 30m, 2h, 1d.")
        return
    until = datetime.now(timezone.utc) + duration
    try:
        await context.bot.restrict_chat_member(chat.id, target.id, permissions=NO_PERMS, until_date=until)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't mute: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"🔇 Muted {name} for {parts[0]}."
    if reason:
        text += f"\nReason: {reason}"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "tmute", update.effective_user.id, target.id, f"{parts[0]} — {reason or ''}".strip(" —"))


async def unmute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, _ = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to unmute.")
        return
    try:
        await context.bot.restrict_chat_member(chat.id, target.id, permissions=FULL_PERMS)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't unmute: {exc}")
        return
    await update.effective_message.reply_text("Unmuted. They can talk again.")
    await log_action(context, chat.id, "unmute", update.effective_user.id, target.id)


# ---------------------------------------------------------------- warns

async def warn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context):
        return
    chat = update.effective_chat
    target, reason = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to warn.")
        return
    if await is_user_admin(chat, target.id, context):
        await update.effective_message.reply_text("I'm not warning an admin.")
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        warn = Warn(
            chat_id=chat.id, user_id=target.id, reason=reason or "",
            warned_by=update.effective_user.id,
        )
        session.add(warn)
        session.flush()
        count = session.query(Warn).filter_by(chat_id=chat.id, user_id=target.id).count()
        limit = db_chat.warn_limit or DEFAULT_WARN_LIMIT
        action = db_chat.warn_action

    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"⚠️ Warned {name} ({count}/{limit})"
    if reason:
        text += f"\nReason: {reason}"

    if count >= limit:
        text += f"\nLimit reached — applying {action}."
        try:
            if action == "ban":
                await context.bot.ban_chat_member(chat.id, target.id)
            elif action == "kick":
                await context.bot.ban_chat_member(chat.id, target.id)
                await context.bot.unban_chat_member(chat.id, target.id)
            else:
                await context.bot.restrict_chat_member(chat.id, target.id, permissions=NO_PERMS)
        except Exception as exc:
            text += f"\n(Action failed: {exc})"
        with get_session() as session:
            session.query(Warn).filter_by(chat_id=chat.id, user_id=target.id).delete()
        await log_action(context, chat.id, "warn_limit_reached", update.effective_user.id, target.id, f"action: {action}")

    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "warn", update.effective_user.id, target.id, reason or "")


async def warns_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    target, _ = await resolve_target_user(update, context)
    target = target or update.effective_user
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        rows = session.query(Warn).filter_by(chat_id=chat.id, user_id=target.id).all()
        limit = db_chat.warn_limit or DEFAULT_WARN_LIMIT
    if not rows:
        await update.effective_message.reply_text("No warnings for that user.")
        return
    lines = [f"{i+1}. {w.reason or 'No reason given'}" for i, w in enumerate(rows)]
    name = mention_html(target.id, target.first_name or str(target.id))
    await update.effective_message.reply_text(
        f"{name} has {len(rows)}/{limit} warnings:\n" + "\n".join(lines),
        parse_mode=ParseMode.HTML,
    )


async def resetwarn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context):
        return
    chat = update.effective_chat
    target, _ = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user.")
        return
    with get_session() as session:
        session.query(Warn).filter_by(chat_id=chat.id, user_id=target.id).delete()
    await update.effective_message.reply_text("Warnings reset for that user.")


# ---------------------------------------------------------------- promote/demote

async def promote_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, title = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to promote.")
        return
    try:
        await context.bot.promote_chat_member(
            chat.id, target.id,
            can_change_info=True, can_delete_messages=True, can_invite_users=True,
            can_restrict_members=True, can_pin_messages=True, can_promote_members=False,
        )
        if title:
            await context.bot.set_chat_administrator_custom_title(chat.id, target.id, title[:16])
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't promote: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    await update.effective_message.reply_text(f"⬆️ Promoted {name}.", parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "promote", update.effective_user.id, target.id)


async def demote_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    chat = update.effective_chat
    target, _ = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to demote.")
        return
    try:
        await context.bot.promote_chat_member(
            chat.id, target.id,
            can_change_info=False, can_delete_messages=False, can_invite_users=False,
            can_restrict_members=False, can_pin_messages=False, can_promote_members=False,
        )
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't demote: {exc}")
        return
    name = mention_html(target.id, target.first_name or str(target.id))
    await update.effective_message.reply_text(f"⬇️ Demoted {name}.", parse_mode=ParseMode.HTML)
    await log_action(context, chat.id, "demote", update.effective_user.id, target.id)


# ---------------------------------------------------------------- purge/pin

async def purge_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    message = update.effective_message
    if not message.reply_to_message:
        await message.reply_text("Reply to the message you want to purge from.")
        return
    chat_id = update.effective_chat.id
    start_id = message.reply_to_message.message_id
    end_id = message.message_id
    deleted = 0
    for msg_id in range(start_id, end_id + 1):
        try:
            await context.bot.delete_message(chat_id, msg_id)
            deleted += 1
        except Exception:
            continue
    note = await context.bot.send_message(chat_id, f"🧹 Purged {deleted} messages.")
    context.application.create_task(_auto_delete(context, chat_id, note.message_id, 5))


async def del_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    message = update.effective_message
    if not message.reply_to_message:
        await message.reply_text("Reply to the message you want deleted.")
        return
    try:
        await message.reply_to_message.delete()
        await message.delete()
    except Exception as exc:
        await message.reply_text(f"Couldn't delete: {exc}")


async def pin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    message = update.effective_message
    if not message.reply_to_message:
        await message.reply_text("Reply to the message you want pinned.")
        return
    loud = context.args and context.args[0].lower() in ("loud", "notify")
    try:
        await context.bot.pin_chat_message(
            update.effective_chat.id,
            message.reply_to_message.message_id,
            disable_notification=not loud,
        )
    except Exception as exc:
        await message.reply_text(f"Couldn't pin: {exc}")
        return
    await message.reply_text("📌 Pinned.")


async def unpin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update, context) or not await _require_bot_admin(update, context):
        return
    try:
        if update.effective_message.reply_to_message:
            await context.bot.unpin_chat_message(
                update.effective_chat.id,
                update.effective_message.reply_to_message.message_id,
            )
        else:
            await context.bot.unpin_chat_message(update.effective_chat.id)
    except Exception as exc:
        await update.effective_message.reply_text(f"Couldn't unpin: {exc}")
        return
    await update.effective_message.reply_text("Unpinned.")


# ---------------------------------------------------------------- utils

async def _auto_delete(context, chat_id, message_id, delay_seconds):
    import asyncio
    await asyncio.sleep(delay_seconds)
    try:
        await context.bot.delete_message(chat_id, message_id)
    except Exception:
        pass


def _parse_duration(text: str) -> timedelta | None:
    if not text or len(text) < 2:
        return None
    unit = text[-1].lower()
    amount = text[:-1]
    if not amount.isdigit():
        return None
    amount = int(amount)
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    if unit == "d":
        return timedelta(days=amount)
    if unit == "w":
        return timedelta(weeks=amount)
    return None
