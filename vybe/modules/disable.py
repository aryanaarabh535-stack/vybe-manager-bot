"""
Command disabling: group admins can turn off individual bot commands in
their own group (e.g. disable /pin if they don't want it used). Enforced by
a handler registered *before* every command handler in main.py — see
`precheck_disabled_command`.
"""
from __future__ import annotations

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import DisabledCommand
from vybe.modules.helpers import is_user_admin

# Commands that must always work, no matter what — otherwise a group could
# lock itself out of ever re-enabling anything, or out of moderation entirely.
PROTECTED_COMMANDS = {
    "start", "help", "disable", "enable", "disabled", "disabledel",
    "ban", "unban", "promote", "demote", "connect", "disconnect",
}


async def disable_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /disable <command> (without the slash)")
        return
    command = context.args[0].lstrip("/").lower()
    if command in PROTECTED_COMMANDS:
        await update.effective_message.reply_text(f"/{command} can't be disabled — it's a protected command.")
        return
    with get_session() as session:
        get_or_create_chat(session, chat.id, chat.title or "")
        exists = session.query(DisabledCommand).filter_by(chat_id=chat.id, command=command).first()
        if not exists:
            session.add(DisabledCommand(chat_id=chat.id, command=command))
    await update.effective_message.reply_text(f"/{command} is now disabled in this group.")


async def enable_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /enable <command>")
        return
    command = context.args[0].lstrip("/").lower()
    with get_session() as session:
        deleted = session.query(DisabledCommand).filter_by(chat_id=chat.id, command=command).delete()
    await update.effective_message.reply_text(
        f"/{command} re-enabled." if deleted else f"/{command} wasn't disabled."
    )


async def disabled_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        rows = session.query(DisabledCommand).filter_by(chat_id=chat.id).all()
    if not rows:
        await update.effective_message.reply_text("No commands are disabled in this group.")
        return
    names = ", ".join(f"/{r.command}" for r in rows)
    await update.effective_message.reply_text(f"Disabled commands:\n{names}")


async def disabledel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text(
            "Usage: /disabledel <on|off>\n"
            "on = silently delete attempts to use a disabled command\n"
            "off = just ignore them (default)"
        )
        return
    on = context.args[0].lower() == "on"
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.disabled_delete = on
    await update.effective_message.reply_text(f"disabledel turned {'on' if on else 'off'}.")


async def precheck_disabled_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Registered as a very-early handler (group=-1) for every command in every
    group chat. If the invoked command is disabled here, stops all further
    handling of this update — the real command handler (registered at the
    default group) never runs.
    """
    message = update.effective_message
    chat = update.effective_chat
    if not message or not message.text or not message.text.startswith("/") or not chat or chat.type == "private":
        return
    command = message.text[1:].split()[0].split("@")[0].lower()
    if command in PROTECTED_COMMANDS:
        return

    with get_session() as session:
        is_disabled = session.query(DisabledCommand).filter_by(chat_id=chat.id, command=command).first() is not None
        delete_it = False
        if is_disabled:
            db_chat = get_or_create_chat(session, chat.id, chat.title or "")
            delete_it = db_chat.disabled_delete

    if is_disabled:
        if delete_it:
            try:
                await message.delete()
            except Exception:
                pass
        raise ApplicationHandlerStop
