"""
Basic commands: /start, /help, /id, /info, settings shortcuts (warn limit,
warn action).
"""
from __future__ import annotations

from telegram import Chat as TgChat, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from vybe.config import BOT_NAME
from vybe.database import get_or_create_chat, get_session
from vybe.modules.helpers import is_user_admin, mention_html

HELP_TEXT = f"""
<b>{BOT_NAME}</b> — a full-featured group management bot.

<b>Admin &amp; moderation</b>
/ban /tban /unban /kick — remove troublemakers
/mute /tmute /unmute — silence a user
/warn /warns /resetwarn — the warning system
/promote /demote — manage other admins
/purge /del /pin /unpin — message housekeeping

<b>Locks &amp; antiflood</b>
/lock /unlock /locks /locktypes — restrict message types
/setflood /setfloodaction — control spam flooding

<b>Welcome / rules / notes / filters</b>
/setwelcome /resetwelcome /welcome on|off /cleanwelcome
/setgoodbye /goodbye on|off
/setrules /rules /clearrules
/save /get /notes /clear — saved notes, recall with #name
/filter /stop /filters — auto-replies to keywords
/addblocklist /unblocklist /blocklist — banned words

<b>Federations</b>
/newfed /joinfed /leavefed /fedinfo
/fpromote /fban /unfban

<b>Captcha</b>
/captcha on|off — require new members to verify they're human

<b>Other</b>
/id — show chat/user ids
/info — show info about a user
""".strip()


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type == TgChat.PRIVATE:
        await update.effective_message.reply_text(
            f"Hi, I'm {BOT_NAME}! Add me to a group and make me admin to get started.\n"
            "Send /help to see everything I can do."
        )
    else:
        await update.effective_message.reply_text(f"{BOT_NAME} is online. Send /help for commands.")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(HELP_TEXT, parse_mode=ParseMode.HTML)


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    message = update.effective_message
    if message.reply_to_message:
        target = message.reply_to_message.from_user
        await message.reply_text(f"User ID: {target.id}\nChat ID: {chat.id}")
    else:
        await message.reply_text(f"Chat ID: {chat.id}\nYour ID: {update.effective_user.id}")


async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from vybe.modules.helpers import resolve_target_user
    target, _ = await resolve_target_user(update, context)
    target = target or update.effective_user
    text = (
        f"<b>User info</b>\n"
        f"ID: <code>{target.id}</code>\n"
        f"First name: {target.first_name or ''}\n"
    )
    if getattr(target, "username", None):
        text += f"Username: @{target.username}\n"
    await update.effective_message.reply_html(text)


# ---------------------------------------------------------------- settings

async def setwarnlimit_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text("Usage: /setwarnlimit <number>")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.warn_limit = int(context.args[0])
    await update.effective_message.reply_text(f"Warn limit set to {context.args[0]}.")


async def setwarnaction_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("mute", "kick", "ban"):
        await update.effective_message.reply_text("Usage: /setwarnaction <mute|kick|ban>")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.warn_action = context.args[0].lower()
    await update.effective_message.reply_text(f"Warn action set to {context.args[0].lower()}.")
