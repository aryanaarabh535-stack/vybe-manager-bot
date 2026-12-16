"""
Auto-reply filters: admins set a keyword, and whenever anyone says it
(as a standalone word/phrase) the bot auto-replies. Also hosts the
blocklist, which deletes messages containing banned words/phrases.
"""
from __future__ import annotations

import re

from telegram import Update
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import BlocklistItem, Filter
from vybe.modules.helpers import is_user_admin


async def addfilter_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    message = update.effective_message
    if not context.args:
        await update.effective_message.reply_text(
            "Usage: /filter <keyword> <reply text> (or reply to media with /filter <keyword>)"
        )
        return
    keyword = context.args[0].lower()
    rest = " ".join(context.args[1:])
    file_id, file_type = None, None
    if message.reply_to_message:
        for attr in ("photo", "video", "document", "sticker", "animation"):
            value = getattr(message.reply_to_message, attr, None)
            if value:
                file_id = value[-1].file_id if attr == "photo" else value.file_id
                file_type = attr
                break
        if not rest and message.reply_to_message.text:
            rest = message.reply_to_message.text

    with get_session() as session:
        get_or_create_chat(session, chat.id, chat.title or "")
        existing = session.query(Filter).filter_by(chat_id=chat.id, keyword=keyword).first()
        if existing:
            existing.reply_text = rest
            existing.file_id = file_id
            existing.file_type = file_type
        else:
            session.add(Filter(chat_id=chat.id, keyword=keyword, reply_text=rest, file_id=file_id, file_type=file_type))
    await update.effective_message.reply_text(f"Filter '{keyword}' saved.")


async def stopfilter_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /stop <keyword>")
        return
    keyword = context.args[0].lower()
    with get_session() as session:
        deleted = session.query(Filter).filter_by(chat_id=chat.id, keyword=keyword).delete()
    await update.effective_message.reply_text("Filter removed." if deleted else "No such filter.")


async def filters_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        rows = session.query(Filter).filter_by(chat_id=chat.id).all()
    if not rows:
        await update.effective_message.reply_text("No filters set in this chat.")
        return
    names = ", ".join(f.keyword for f in rows)
    await update.effective_message.reply_text(f"Active filters:\n{names}")


async def check_filters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message or not message.text:
        return
    chat_id = update.effective_chat.id
    text_lower = message.text.lower()

    with get_session() as session:
        rows = session.query(Filter).filter_by(chat_id=chat_id).all()
        matches = [f for f in rows if re.search(rf"\b{re.escape(f.keyword)}\b", text_lower)]
        if not matches:
            return
        match = matches[0]
        reply_text, file_id, file_type = match.reply_text, match.file_id, match.file_type

    if file_id:
        sender = {
            "photo": context.bot.send_photo, "video": context.bot.send_video,
            "document": context.bot.send_document, "sticker": context.bot.send_sticker,
            "animation": context.bot.send_animation,
        }.get(file_type)
        if sender:
            kwargs = {"chat_id": chat_id}
            if file_type == "sticker":
                kwargs["sticker"] = file_id
            else:
                kwargs[file_type] = file_id
                if reply_text:
                    kwargs["caption"] = reply_text
            await sender(**kwargs)
            return
    if reply_text:
        await message.reply_text(reply_text)


# ---------------------------------------------------------------- blocklist

async def addblocklist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /addblocklist <word or phrase>")
        return
    trigger = " ".join(context.args).lower()
    with get_session() as session:
        get_or_create_chat(session, chat.id, chat.title or "")
        exists = session.query(BlocklistItem).filter_by(chat_id=chat.id, trigger=trigger).first()
        if not exists:
            session.add(BlocklistItem(chat_id=chat.id, trigger=trigger))
    await update.effective_message.reply_text(f"Added '{trigger}' to the blocklist.")


async def unblocklist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /unblocklist <word or phrase>")
        return
    trigger = " ".join(context.args).lower()
    with get_session() as session:
        deleted = session.query(BlocklistItem).filter_by(chat_id=chat.id, trigger=trigger).delete()
    await update.effective_message.reply_text("Removed." if deleted else "Not in the blocklist.")


async def blocklist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        rows = session.query(BlocklistItem).filter_by(chat_id=chat.id).all()
    if not rows:
        await update.effective_message.reply_text("Blocklist is empty.")
        return
    await update.effective_message.reply_text(
        "Blocked words/phrases:\n" + "\n".join(f"• {r.trigger}" for r in rows)
    )


async def enforce_blocklist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not message or not message.text or not chat or chat.type == "private":
        return
    if await is_user_admin(chat, user.id, context):
        return

    text_lower = message.text.lower()
    with get_session() as session:
        rows = session.query(BlocklistItem).filter_by(chat_id=chat.id).all()
        hit = any(re.search(rf"\b{re.escape(r.trigger)}\b", text_lower) for r in rows)
    if hit:
        try:
            await message.delete()
        except Exception:
            pass
