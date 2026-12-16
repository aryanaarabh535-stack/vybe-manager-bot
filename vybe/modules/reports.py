"""
User reporting: /report (reply to a message) pings the group's admins and
logs the report. Admins can review open reports with /reports and dismiss
them with the inline button or /setreport off to disable it entirely.
"""
from __future__ import annotations

from datetime import datetime, timezone

from telegram import (
    InlineKeyboardButton, InlineKeyboardMarkup, Update,
)
from telegram.constants import ChatType, ParseMode
from telegram.ext import ContextTypes

from vybe.database import get_or_create_chat, get_session
from vybe.models import Report
from vybe.modules.helpers import is_user_admin, mention_html

_REPORT_COOLDOWN_SECONDS = 60
# (chat_id, reporter_id) -> last report time, to stop someone spamming reports
_last_report: dict[tuple[int, int], datetime] = {}


async def report_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    reporter = update.effective_user

    if chat.type == ChatType.PRIVATE:
        await message.reply_text("Use /report by replying to a message inside a group.")
        return

    if not message.reply_to_message:
        await message.reply_text("Reply to the message you want to report, with /report.")
        return

    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        mode = db_chat.report_mode

    if mode == "off":
        await message.reply_text("Reporting is disabled in this group.")
        return
    if mode == "admin" and not await is_user_admin(chat, reporter.id, context):
        await message.reply_text("Only admins can file reports in this group.")
        return

    reported_user = message.reply_to_message.from_user
    if not reported_user:
        await message.reply_text("Can't report that message (no identifiable user).")
        return
    if reported_user.id == reporter.id:
        await message.reply_text("You can't report your own message.")
        return
    if await is_user_admin(chat, reported_user.id, context):
        await message.reply_text("That user is an admin here.")
        return

    key = (chat.id, reporter.id)
    now = datetime.now(timezone.utc)
    last = _last_report.get(key)
    if last and (now - last).total_seconds() < _REPORT_COOLDOWN_SECONDS:
        await message.reply_text("You're reporting too often — please wait a bit.")
        return
    _last_report[key] = now

    with get_session() as session:
        report = Report(
            chat_id=chat.id, reported_user_id=reported_user.id,
            reporter_id=reporter.id, message_id=message.reply_to_message.message_id,
        )
        session.add(report)
        session.flush()
        report_id = report.id

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Dismiss", callback_data=f"report_dismiss:{report_id}"),
    ]])
    reported_name = mention_html(reported_user.id, reported_user.first_name or str(reported_user.id))
    reporter_name = mention_html(reporter.id, reporter.first_name or str(reporter.id))
    text = (
        f"🚩 <b>Report #{report_id}</b> — admins, please review\n"
        f"{reporter_name} reported {reported_name}'s message."
    )
    try:
        await message.reply_to_message.reply_html(text, reply_markup=keyboard)
    except Exception:
        await message.reply_html(text, reply_markup=keyboard)


async def report_dismiss_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    chat = update.effective_chat
    if not await is_user_admin(chat, query.from_user.id, context):
        await query.answer("Only admins can dismiss reports.", show_alert=True)
        return
    report_id = int(query.data.split(":")[1])
    with get_session() as session:
        report = session.get(Report, report_id)
        if report:
            report.status = "dismissed"
    await query.answer("Report dismissed.")
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass


async def reports_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    with get_session() as session:
        rows = (
            session.query(Report)
            .filter_by(chat_id=chat.id, status="open")
            .order_by(Report.created_at.desc())
            .limit(20)
            .all()
        )
    if not rows:
        await update.effective_message.reply_text("No open reports.")
        return
    lines = [
        f"#{r.id} — reported user <code>{r.reported_user_id}</code> by <code>{r.reporter_id}</code> "
        f"({r.created_at.strftime('%Y-%m-%d %H:%M')})"
        for r in rows
    ]
    await update.effective_message.reply_text(
        "Open reports:\n" + "\n".join(lines), parse_mode=ParseMode.HTML
    )


async def setreport_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Legacy alias some Rose users expect: /setreport on|off."""
    await reportmode_cmd(update, context)


async def reportmode_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not await is_user_admin(chat, update.effective_user.id, context):
        await update.effective_message.reply_text("Admins only.")
        return
    valid = ("all", "admin", "off", "on")
    if not context.args or context.args[0].lower() not in valid:
        await update.effective_message.reply_text(
            "Usage: /reportmode <all|admin|off>\n"
            "all = any member can /report, admin = admins only, off = disabled"
        )
        return
    choice = context.args[0].lower()
    choice = "all" if choice == "on" else choice
    with get_session() as session:
        db_chat = get_or_create_chat(session, chat.id, chat.title or "")
        db_chat.report_mode = choice
    await update.effective_message.reply_text(f"Report mode set to '{choice}'.")
