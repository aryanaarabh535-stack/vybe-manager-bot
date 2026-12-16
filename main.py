"""
Vybe Manager - entry point.

Run with:  python main.py
Make sure you've created a .env file first (see .env.example).
"""
import logging

from telegram import Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters,
)

from vybe.config import BOT_TOKEN
from vybe.database import init_db
from vybe.modules import (
    admin, adminlog, afk, basic, captcha, disable, federations,
    filters as filters_module, locks, notes, reports, welcome,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("vybe")


def build_application() -> Application:
    app = Application.builder().token(BOT_TOKEN).build()

    # ---- command-disable precheck: must run before any CommandHandler ----
    app.add_handler(MessageHandler(filters.COMMAND & filters.ChatType.GROUPS, disable.precheck_disabled_command), group=-1)
    app.add_handler(CommandHandler("disable", disable.disable_cmd))
    app.add_handler(CommandHandler("enable", disable.enable_cmd))
    app.add_handler(CommandHandler("disabled", disable.disabled_cmd))
    app.add_handler(CommandHandler("disabledel", disable.disabledel_cmd))

    # ---- admin action logging ----
    app.add_handler(CommandHandler("setlog", adminlog.setlog_cmd))
    app.add_handler(CommandHandler("unsetlog", adminlog.unsetlog_cmd))
    app.add_handler(CommandHandler("logchannel", adminlog.logchannel_cmd))

    # ---- user reports ----
    app.add_handler(CommandHandler("report", reports.report_cmd))
    app.add_handler(CommandHandler("reports", reports.reports_cmd))
    app.add_handler(CommandHandler("setreport", reports.setreport_cmd))
    app.add_handler(CommandHandler("reportmode", reports.reportmode_cmd))
    app.add_handler(CallbackQueryHandler(reports.report_dismiss_callback, pattern=r"^report_dismiss:"))

    # ---- AFK ----
    app.add_handler(CommandHandler("afk", afk.afk_cmd))

    # ---- basic ----
    app.add_handler(CommandHandler("start", basic.start_cmd))
    app.add_handler(CommandHandler("help", basic.help_cmd))
    app.add_handler(CommandHandler("id", basic.id_cmd))
    app.add_handler(CommandHandler("info", basic.info_cmd))
    app.add_handler(CommandHandler("setwarnlimit", basic.setwarnlimit_cmd))
    app.add_handler(CommandHandler("setwarnaction", basic.setwarnaction_cmd))

    # ---- admin & moderation ----
    app.add_handler(CommandHandler("ban", admin.ban_cmd))
    app.add_handler(CommandHandler("tban", admin.tban_cmd))
    app.add_handler(CommandHandler("unban", admin.unban_cmd))
    app.add_handler(CommandHandler("kick", admin.kick_cmd))
    app.add_handler(CommandHandler("mute", admin.mute_cmd))
    app.add_handler(CommandHandler("tmute", admin.tmute_cmd))
    app.add_handler(CommandHandler("unmute", admin.unmute_cmd))
    app.add_handler(CommandHandler("warn", admin.warn_cmd))
    app.add_handler(CommandHandler("warns", admin.warns_cmd))
    app.add_handler(CommandHandler("resetwarn", admin.resetwarn_cmd))
    app.add_handler(CommandHandler("promote", admin.promote_cmd))
    app.add_handler(CommandHandler("demote", admin.demote_cmd))
    app.add_handler(CommandHandler("purge", admin.purge_cmd))
    app.add_handler(CommandHandler("del", admin.del_cmd))
    app.add_handler(CommandHandler("pin", admin.pin_cmd))
    app.add_handler(CommandHandler("unpin", admin.unpin_cmd))

    # ---- locks & antiflood ----
    app.add_handler(CommandHandler("lock", locks.lock_cmd))
    app.add_handler(CommandHandler("unlock", locks.unlock_cmd))
    app.add_handler(CommandHandler("locks", locks.locks_cmd))
    app.add_handler(CommandHandler("locktypes", locks.locktypes_cmd))
    app.add_handler(CommandHandler("setflood", locks.setflood_cmd))
    app.add_handler(CommandHandler("setfloodaction", locks.setfloodaction_cmd))

    # ---- welcome / rules ----
    app.add_handler(CommandHandler("setwelcome", welcome.setwelcome_cmd))
    app.add_handler(CommandHandler("resetwelcome", welcome.resetwelcome_cmd))
    app.add_handler(CommandHandler("welcome", welcome.welcome_toggle_cmd))
    app.add_handler(CommandHandler("cleanwelcome", welcome.cleanwelcome_cmd))
    app.add_handler(CommandHandler("setgoodbye", welcome.setgoodbye_cmd))
    app.add_handler(CommandHandler("goodbye", welcome.goodbye_toggle_cmd))
    app.add_handler(CommandHandler("setrules", welcome.setrules_cmd))
    app.add_handler(CommandHandler("rules", welcome.rules_cmd))
    app.add_handler(CommandHandler("clearrules", welcome.clearrules_cmd))

    # ---- notes ----
    app.add_handler(CommandHandler("save", notes.save_cmd))
    app.add_handler(CommandHandler("get", notes.get_cmd))
    app.add_handler(CommandHandler("notes", notes.notes_cmd))
    app.add_handler(CommandHandler("clear", notes.clear_cmd))

    # ---- filters & blocklist ----
    app.add_handler(CommandHandler("filter", filters_module.addfilter_cmd))
    app.add_handler(CommandHandler("stop", filters_module.stopfilter_cmd))
    app.add_handler(CommandHandler("filters", filters_module.filters_cmd))
    app.add_handler(CommandHandler("addblocklist", filters_module.addblocklist_cmd))
    app.add_handler(CommandHandler("unblocklist", filters_module.unblocklist_cmd))
    app.add_handler(CommandHandler("blocklist", filters_module.blocklist_cmd))

    # ---- federations ----
    app.add_handler(CommandHandler("newfed", federations.newfed_cmd))
    app.add_handler(CommandHandler("joinfed", federations.joinfed_cmd))
    app.add_handler(CommandHandler("leavefed", federations.leavefed_cmd))
    app.add_handler(CommandHandler("fedinfo", federations.fedinfo_cmd))
    app.add_handler(CommandHandler("fpromote", federations.fpromote_cmd))
    app.add_handler(CommandHandler("fban", federations.fban_cmd))
    app.add_handler(CommandHandler("unfban", federations.unfban_cmd))

    # ---- captcha ----
    app.add_handler(CommandHandler("captcha", captcha.captcha_toggle_cmd))
    app.add_handler(CallbackQueryHandler(captcha.captcha_button_handler, pattern=r"^captcha:"))

    # ---- new / left chat members (welcome, captcha, fed-ban enforcement) ----
    member_filter = filters.StatusUpdate.NEW_CHAT_MEMBERS
    app.add_handler(MessageHandler(member_filter, welcome.greet_new_members), group=1)
    app.add_handler(MessageHandler(member_filter, captcha.handle_new_member_captcha), group=1)
    app.add_handler(MessageHandler(member_filter, federations.enforce_fed_ban_on_join), group=1)
    app.add_handler(
        MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, welcome.farewell_member), group=1
    )

    # ---- every other group text/media message: locks, antiflood, blocklist, filters, #notes ----
    generic_filter = filters.ChatType.GROUPS & ~filters.COMMAND
    app.add_handler(MessageHandler(generic_filter, locks.enforce_locks_and_flood), group=2)
    app.add_handler(MessageHandler(generic_filter & filters.TEXT, filters_module.enforce_blocklist), group=2)
    app.add_handler(MessageHandler(generic_filter & filters.TEXT, filters_module.check_filters), group=3)
    app.add_handler(MessageHandler(generic_filter & filters.Regex(r"^#\w+"), notes.hashtag_note_trigger), group=3)
    app.add_handler(MessageHandler(generic_filter & filters.TEXT, afk.check_afk), group=3)

    return app


def main():
    init_db()
    app = build_application()
    logger.info("Vybe Manager starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
