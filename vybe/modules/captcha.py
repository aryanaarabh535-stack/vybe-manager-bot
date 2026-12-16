"""
Join captcha: new members are muted until they solve a simple math
captcha (button-based). If they fail to respond within the timeout,
they're kicked (configurable).
"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone

from telegram import (
    ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Update,
)
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import PendingCaptcha
from vybe.modules.admin import FULL_PERMS, NO_PERMS
from vybe.modules.adminlog import log_action
from vybe.modules.helpers import is_user_admin, mention_html

MUTE_UNTIL_CAPTCHA = ChatPermissions(can_send_messages=False)


def _make_question():
    a, b = random.randint(1, 9), random.randint(1, 9)
    correct = a + b
    options = {correct}
    while len(options) < 4:
        options.add(correct + random.randint(-5, 5))
    options = list(options)
    random.shuffle(options)
    return f"{a} + {b} = ?", correct, options


async def captcha_toggle_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text("Usage: /captcha <on|off>")
        return
    on = context.args[0].lower() == "on"
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.captcha_enabled = on
    await update.effective_message.reply_text(f"Join captcha turned {'on' if on else 'off'}.")


async def handle_new_member_captcha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mutes new members and sends a captcha, if enabled for this chat."""
    message = update.effective_message
    chat = update.effective_chat
    if not message.new_chat_members:
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        enabled = db_chat.captcha_enabled
        timeout = db_chat.captcha_timeout_seconds
        kick_on_fail = db_chat.captcha_kick_on_fail

    if not enabled:
        return

    for member in message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await context.bot.restrict_chat_member(chat.id, member.id, permissions=NO_PERMS)
        except Exception:
            pass

        question, correct, options = _make_question()
        buttons = [
            InlineKeyboardButton(str(opt), callback_data=f"captcha:{member.id}:{opt}")
            for opt in options
        ]
        keyboard = InlineKeyboardMarkup([buttons])
        name = mention_html(member.id, member.first_name or "there")
        sent = await message.reply_html(
            f"Welcome {name}! Please solve this to prove you're human:\n<b>{question}</b>\n"
            f"You have {timeout} seconds.",
            reply_markup=keyboard,
        )

        expires_at = datetime.now(timezone.utc) + timedelta(seconds=timeout)
        with get_session() as session:
            existing = session.query(PendingCaptcha).filter_by(chat_id=chat.id, user_id=member.id).first()
            if existing:
                session.delete(existing)
                session.flush()
            session.add(PendingCaptcha(
                chat_id=chat.id, user_id=member.id, correct_answer=str(correct),
                join_msg_id=sent.message_id, service_msg_id=message.message_id,
                expires_at=expires_at,
            ))

        context.application.create_task(
            _expire_captcha(context, chat.id, member.id, timeout, kick_on_fail)
        )


async def captcha_button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    _, user_id_str, answer = query.data.split(":")
    user_id = int(user_id_str)

    if query.from_user.id != user_id:
        await query.answer("This captcha isn't for you.", show_alert=True)
        return

    chat_id = query.message.chat.id
    with get_session() as session:
        pending = session.query(PendingCaptcha).filter_by(chat_id=chat_id, user_id=user_id).first()
        if not pending:
            await query.answer("Already handled.", show_alert=True)
            return
        correct = pending.correct_answer

    if answer == correct:
        try:
            await context.bot.restrict_chat_member(chat_id, user_id, permissions=FULL_PERMS)
        except Exception:
            pass
        await query.answer("Correct! You can chat now.")
        try:
            await query.message.delete()
        except Exception:
            pass
        with get_session() as session:
            session.query(PendingCaptcha).filter_by(chat_id=chat_id, user_id=user_id).delete()
        await log_action(context, chat_id, "captcha_pass", None, user_id)
    else:
        await query.answer("Wrong answer, try again.", show_alert=True)


async def _expire_captcha(context, chat_id, user_id, timeout, kick_on_fail):
    await asyncio.sleep(timeout)
    with get_session() as session:
        pending = session.query(PendingCaptcha).filter_by(chat_id=chat_id, user_id=user_id).first()
        if not pending:
            return  # already solved
        join_msg_id = pending.join_msg_id
        session.delete(pending)

    try:
        await context.bot.delete_message(chat_id, join_msg_id)
    except Exception:
        pass

    if kick_on_fail:
        try:
            await context.bot.ban_chat_member(chat_id, user_id)
            await context.bot.unban_chat_member(chat_id, user_id)
        except Exception:
            pass
    await log_action(context, chat_id, "captcha_fail", None, user_id, f"kicked: {kick_on_fail}")
