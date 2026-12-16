"""
Federations: a shared ban list across multiple groups. The group owner
creates a federation, joins their groups to it, and fbans propagate a
ban to every joined group instantly.
"""
from __future__ import annotations

import uuid

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import Chat, FedAdmin, FedBan, Federation
from vybe.modules.helpers import is_user_admin, mention_html, resolve_target_user


async def newfed_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Create a new federation. Works in private chat or a group (creator becomes fed owner)."""
    user = update.effective_user
    if not context.args:
        await update.effective_message.reply_text("Usage: /newfed <federation name>")
        return
    name = " ".join(context.args)
    fed_id = uuid.uuid4().hex[:12]
    with get_session() as session:
        session.add(Federation(fed_id=fed_id, name=name, owner_id=user.id))
        session.add(FedAdmin(fed_id=fed_id, user_id=user.id))
    await update.effective_message.reply_text(
        f"Federation '{name}' created.\nFedID: <code>{fed_id}</code>\n"
        f"Join a group to it with /joinfed {fed_id} (run in that group).",
        parse_mode=ParseMode.HTML,
    )


async def joinfed_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not await is_user_admin(chat, user.id, context):
        await update.effective_message.reply_text("Only group admins can join a federation.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /joinfed <fed id>")
        return
    fed_id = context.args[0]
    with get_session() as session:
        fed = session.get(Federation, fed_id)
        if not fed:
            await update.effective_message.reply_text("No federation with that id.")
            return
        is_fed_admin = session.query(FedAdmin).filter_by(fed_id=fed_id, user_id=user.id).first()
        if not is_fed_admin and fed.owner_id != user.id:
            await update.effective_message.reply_text("You're not an admin of that federation.")
            return
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.fed_id = fed_id
        fed_name = fed.name
    await update.effective_message.reply_text(f"This group has joined federation '{fed_name}'.")


async def leavefed_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.fed_id = None
    await update.effective_message.reply_text("This group has left its federation.")


async def fedinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        if not db_chat.fed_id:
            await update.effective_message.reply_text("This group isn't part of a federation.")
            return
        fed = session.get(Federation, db_chat.fed_id)
        ban_count = session.query(FedBan).filter_by(fed_id=db_chat.fed_id).count()
        admin_count = session.query(FedAdmin).filter_by(fed_id=db_chat.fed_id).count()
        chat_count = session.query(Chat).filter_by(fed_id=db_chat.fed_id).count()
    await update.effective_message.reply_text(
        f"Federation: {fed.name}\nFedID: {fed.fed_id}\n"
        f"Admins: {admin_count} | Banned users: {ban_count} | Groups: {chat_count}"
    )


async def fpromote_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add a federation admin. Owner only."""
    chat = update.effective_chat
    user = update.effective_user
    target, _ = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to add as fed admin.")
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        if not db_chat.fed_id:
            await update.effective_message.reply_text("This group isn't part of a federation.")
            return
        fed = session.get(Federation, db_chat.fed_id)
        if fed.owner_id != user.id:
            await update.effective_message.reply_text("Only the federation owner can do that.")
            return
        exists = session.query(FedAdmin).filter_by(fed_id=fed.fed_id, user_id=target.id).first()
        if not exists:
            session.add(FedAdmin(fed_id=fed.fed_id, user_id=target.id))
    await update.effective_message.reply_text("Added as federation admin.")


async def fban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    target, reason = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to fban.")
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        if not db_chat.fed_id:
            await update.effective_message.reply_text("This group isn't part of a federation.")
            return
        fed_id = db_chat.fed_id
        is_admin = session.query(FedAdmin).filter_by(fed_id=fed_id, user_id=user.id).first()
        fed = session.get(Federation, fed_id)
        if not is_admin and fed.owner_id != user.id:
            await update.effective_message.reply_text("Only federation admins can fban.")
            return
        existing = session.query(FedBan).filter_by(fed_id=fed_id, user_id=target.id).first()
        if existing:
            existing.reason = reason or existing.reason
        else:
            session.add(FedBan(fed_id=fed_id, user_id=target.id, reason=reason or "", banned_by=user.id))
        member_chat_ids = [c.chat_id for c in session.query(Chat).filter_by(fed_id=fed_id).all()]

    banned_in = 0
    for cid in member_chat_ids:
        try:
            await context.bot.ban_chat_member(cid, target.id)
            banned_in += 1
        except Exception:
            continue

    name = mention_html(target.id, target.first_name or str(target.id))
    text = f"🌐 Fbanned {name} across {banned_in} group(s)."
    if reason:
        text += f"\nReason: {reason}"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def unfban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    target, _ = await resolve_target_user(update, context)
    if not target:
        await update.effective_message.reply_text("Reply to or specify a user to unfban.")
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        if not db_chat.fed_id:
            await update.effective_message.reply_text("This group isn't part of a federation.")
            return
        fed_id = db_chat.fed_id
        is_admin = session.query(FedAdmin).filter_by(fed_id=fed_id, user_id=user.id).first()
        fed = session.get(Federation, fed_id)
        if not is_admin and fed.owner_id != user.id:
            await update.effective_message.reply_text("Only federation admins can unfban.")
            return
        session.query(FedBan).filter_by(fed_id=fed_id, user_id=target.id).delete()
        member_chat_ids = [c.chat_id for c in session.query(Chat).filter_by(fed_id=fed_id).all()]

    for cid in member_chat_ids:
        try:
            await context.bot.unban_chat_member(cid, target.id, only_if_banned=True)
        except Exception:
            continue
    await update.effective_message.reply_text("Unfbanned across the federation.")


async def enforce_fed_ban_on_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """If a federation-banned user joins a federated group, remove them immediately."""
    message = update.effective_message
    chat = update.effective_chat
    if not message or not message.new_chat_members:
        return
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        fed_id = db_chat.fed_id
        if not fed_id:
            return
        banned_ids = {
            b.user_id for b in session.query(FedBan).filter_by(fed_id=fed_id).all()
        }
    for member in message.new_chat_members:
        if member.id in banned_ids:
            try:
                await context.bot.ban_chat_member(chat.id, member.id)
            except Exception:
                pass
