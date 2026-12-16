"""
Saved notes: admins save a piece of text/media under a name, anyone can
recall it with #notename or /get notename.
"""
from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import Note
from vybe.modules.helpers import is_user_admin

_FILE_ATTRS = ("photo", "video", "document", "sticker", "animation", "voice", "audio")


def _extract_file(message):
    for attr in _FILE_ATTRS:
        value = getattr(message, attr, None)
        if value:
            file_id = value[-1].file_id if attr == "photo" else value.file_id
            return file_id, attr
    return None, None


async def save_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    message = update.effective_message
    if not context.args:
        await update.effective_message.reply_text(
            "Usage: /save <name> <text> (or reply to media with /save <name>)"
        )
        return
    name = context.args[0].lower()
    rest = " ".join(context.args[1:])
    file_id, file_type = (None, None)
    if message.reply_to_message:
        file_id, file_type = _extract_file(message.reply_to_message)
        if not rest and message.reply_to_message.text:
            rest = message.reply_to_message.text
        if not rest and message.reply_to_message.caption:
            rest = message.reply_to_message.caption

    with get_session() as session:
        get_or_create_chat(session, chat.id, chat.title or "")
        note = session.query(Note).filter_by(chat_id=chat.id, name=name).first()
        if note:
            note.text = rest
            note.file_id = file_id
            note.file_type = file_type
        else:
            session.add(Note(chat_id=chat.id, name=name, text=rest, file_id=file_id, file_type=file_type))
    await update.effective_message.reply_text(f"Saved note '{name}'. Get it with /get {name} or #{name}.")


async def _send_note(message, name, chat_id, context):
    with get_session() as session:
        note = session.query(Note).filter_by(chat_id=chat_id, name=name).first()
        if not note:
            return False
        text, file_id, file_type = note.text, note.file_id, note.file_type

    if file_id:
        sender = {
            "photo": context.bot.send_photo,
            "video": context.bot.send_video,
            "document": context.bot.send_document,
            "sticker": context.bot.send_sticker,
            "animation": context.bot.send_animation,
            "voice": context.bot.send_voice,
            "audio": context.bot.send_audio,
        }.get(file_type)
        if sender:
            kwargs = {"chat_id": chat_id}
            if file_type == "sticker":
                kwargs["sticker"] = file_id
            else:
                kwargs[file_type if file_type != "animation" else "animation"] = file_id
                if text:
                    kwargs["caption"] = text
            await sender(**kwargs)
            return True
    if text:
        await context.bot.send_message(chat_id, text)
        return True
    return False


async def get_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.effective_message.reply_text("Usage: /get <note name>")
        return
    name = context.args[0].lower()
    found = await _send_note(update.effective_message, name, update.effective_chat.id, context)
    if not found:
        await update.effective_message.reply_text("No such note.")


async def hashtag_note_trigger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message or not message.text or not message.text.startswith("#"):
        return
    name = message.text[1:].split()[0].lower()
    if not name:
        return
    await _send_note(message, name, update.effective_chat.id, context)


async def notes_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        rows = session.query(Note).filter_by(chat_id=chat.id).all()
    if not rows:
        await update.effective_message.reply_text("No notes saved in this chat.")
        return
    names = ", ".join(f"#{n.name}" for n in rows)
    await update.effective_message.reply_text(f"Saved notes:\n{names}")


async def clear_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /clear <note name>")
        return
    name = context.args[0].lower()
    with get_session() as session:
        deleted = session.query(Note).filter_by(chat_id=chat.id, name=name).delete()
    await update.effective_message.reply_text("Note deleted." if deleted else "No such note.")
