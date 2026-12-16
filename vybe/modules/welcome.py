"""
Welcome / goodbye messages and group rules.

Welcome text supports simple {placeholders}:
  {first}, {last}, {fullname}, {username}, {mention}, {chatname}, {count}
"""
from __future__ import annotations

from telegram import ChatMemberUpdated, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.modules.helpers import is_user_admin, mention_html


def _format_text(template: str, user, chat) -> str:
    fullname = (user.first_name or "") + ((" " + user.last_name) if user.last_name else "")
    return (
        template
        .replace("{first}", user.first_name or "")
        .replace("{last}", user.last_name or "")
        .replace("{fullname}", fullname.strip() or user.first_name or "")
        .replace("{username}", f"@{user.username}" if user.username else user.first_name or "")
        .replace("{mention}", mention_html(user.id, user.first_name or "there"))
        .replace("{chatname}", chat.title or "the group")
    )


async def greet_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    if not message.new_chat_members:
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        enabled = db_chat.welcome_enabled
        template = db_chat.welcome_text
        clean = db_chat.clean_welcome
        last_msg_id = db_chat.last_welcome_msg_id

    if not enabled:
        return

    if clean and last_msg_id:
        try:
            await context.bot.delete_message(chat.id, last_msg_id)
        except Exception:
            pass

    for member in message.new_chat_members:
        if member.is_bot and member.id == context.bot.id:
            continue
        text = _format_text(template, member, chat)
        sent = await message.reply_text(text, parse_mode=ParseMode.HTML)
        if clean:
            with get_session() as session:
                db_chat = get_or_create_chat(session, chat.id, chat.title or "")
                db_chat.last_welcome_msg_id = sent.message_id


async def farewell_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    member = message.left_chat_member
    if not member or member.id == context.bot.id:
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        enabled = db_chat.goodbye_enabled
        template = db_chat.goodbye_text

    if not enabled:
        return

    text = _format_text(template, member, chat)
    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def setwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    message = update.effective_message
    text = message.text.split(None, 1)
    if len(text) < 2:
        await update.effective_message.reply_text(
            "Usage: /setwelcome <text>\n"
            "Placeholders: {first} {last} {fullname} {username} {mention} {chatname}"
        )
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.welcome_text = text[1]
    await update.effective_message.reply_text("Welcome message updated.")


async def resetwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.welcome_text = "Hey {mention}, welcome to {chatname}!"
    await update.effective_message.reply_text("Welcome message reset to default.")


async def welcome_toggle_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text("Usage: /welcome <on|off>")
        return
    on = context.args[0].lower() == "on"
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.welcome_enabled = on
    await update.effective_message.reply_text(f"Welcome messages turned {'on' if on else 'off'}.")


async def goodbye_toggle_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text("Usage: /goodbye <on|off>")
        return
    on = context.args[0].lower() == "on"
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.goodbye_enabled = on
    await update.effective_message.reply_text(f"Goodbye messages turned {'on' if on else 'off'}.")


async def setgoodbye_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    text = update.effective_message.text.split(None, 1)
    if len(text) < 2:
        await update.effective_message.reply_text("Usage: /setgoodbye <text>")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.goodbye_text = text[1]
    await update.effective_message.reply_text("Goodbye message updated.")


async def cleanwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text("Usage: /cleanwelcome <on|off>")
        return
    on = context.args[0].lower() == "on"
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.clean_welcome = on
    await update.effective_message.reply_text(f"Clean-welcome turned {'on' if on else 'off'}.")


# ---------------------------------------------------------------- rules

async def setrules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    text = update.effective_message.text.split(None, 1)
    if len(text) < 2:
        await update.effective_message.reply_text("Usage: /setrules <text>")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.rules_text = text[1]
    await update.effective_message.reply_text("Rules updated.")


async def rules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        rules = db_chat.rules_text
    if not rules:
        await update.effective_message.reply_text("No rules have been set for this group yet.")
    else:
        await update.effective_message.reply_text(rules)


async def clearrules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.rules_text = ""
    await update.effective_message.reply_text("Rules cleared.")
