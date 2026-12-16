"""
Shared helpers used by every module: permission checks, extracting a
"target user" from a command (reply / @username / numeric id), and
small formatting utilities.
"""
from __future__ import annotations

import html
from typing import Optional

from telegram import Chat as TgChat, Update, User as TgUser
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from vybe.config import SUDO_USERS
from vybe.database import get_session, upsert_user
from vybe.models import User as DbUser


def is_sudo(user_id: int) -> bool:
    return user_id in SUDO_USERS


async def is_user_admin(chat, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if chat.type == TgChat.PRIVATE:
        return True
    if is_sudo(user_id):
        return True
    try:
        member = await context.bot.get_chat_member(chat.id, user_id)
    except Exception:
        return False
    return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


async def is_bot_admin(chat, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        me = await context.bot.get_chat_member(chat.id, context.bot.id)
    except Exception:
        return False
    return me.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


def mention_html(user_id: int, name: str) -> str:
    safe_name = html.escape(name or "there")
    return f'<a href="tg://user?id={user_id}">{safe_name}</a>'


async def resolve_target_user(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> tuple[Optional[TgUser], Optional[str]]:
    """
    Figures out which user a moderation command is targeting.
    Priority: reply-to-message > @username/id in args.
    Returns (telegram_user_or_None, remaining_reason_text_or_None).
    telegram_user may be None if we only have an id/username we can't
    resolve to a live TgUser object (still usable for ban-by-id).
    """
    message = update.effective_message
    args = context.args or []

    if message.reply_to_message and message.reply_to_message.from_user:
        reason = " ".join(args) if args else None
        return message.reply_to_message.from_user, reason

    if args:
        target = args[0]
        reason = " ".join(args[1:]) if len(args) > 1 else None
        if target.startswith("@"):
            username = target[1:]
            with get_session() as session:
                row = session.query(DbUser).filter(DbUser.username == username).first()
                if row:
                    fake = TgUser(id=row.user_id, first_name=row.first_name, is_bot=False, username=row.username)
                    return fake, reason
            return None, reason
        if target.isdigit():
            fake = TgUser(id=int(target), first_name="", is_bot=False)
            return fake, reason

    return None, None


def cache_user_from_update(update: Update) -> None:
    user = update.effective_user
    if not user:
        return
    with get_session() as session:
        upsert_user(session, user.id, user.username, user.first_name, user.last_name)


def chat_display_name(chat) -> str:
    return chat.title or chat.first_name or "this chat"
