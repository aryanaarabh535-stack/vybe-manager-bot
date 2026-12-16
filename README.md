# Vybe Manager

A full-featured Telegram group-management bot, built from scratch in Python
with [python-telegram-bot](https://python-telegram-bot.org/), modeled on the
feature set of the well-known [Rose bot](https://missrose.org) (`@MissRose_bot`):
admin tools, locks, antiflood, warns, welcome/goodbye messages, notes,
filters, a word blocklist, federations (shared ban lists across groups), and
a join captcha.

This is an original implementation — it does not reuse Rose's source code —
but aims to cover the same ground so it can be used as a drop-in alternative
for a Telegram community.

## Features

- **Admin & moderation**: `/ban`, `/tban`, `/unban`, `/kick`, `/mute`, `/tmute`,
  `/unmute`, `/warn`, `/warns`, `/resetwarn`, `/promote`, `/demote`, `/purge`,
  `/del`, `/pin`, `/unpin`
- **Locks & antiflood**: `/lock`, `/unlock`, `/locks`, `/locktypes`,
  `/setflood`, `/setfloodaction` — block link/media/sticker/etc. spam and
  auto-mute/kick/ban users who flood the chat
- **Welcome/goodbye/rules**: `/setwelcome`, `/resetwelcome`, `/welcome on|off`,
  `/cleanwelcome`, `/setgoodbye`, `/goodbye on|off`, `/setrules`, `/rules`,
  `/clearrules`
- **Notes**: `/save`, `/get`, `/notes`, `/clear` — recall saved text/media
  with `#notename`
- **Filters & blocklist**: `/filter`, `/stop`, `/filters`, `/addblocklist`,
  `/unblocklist`, `/blocklist`
- **Federations**: `/newfed`, `/joinfed`, `/leavefed`, `/fedinfo`,
  `/fpromote`, `/fban`, `/unfban` — ban a user once, have it apply across
  every group in the federation
- **Join captcha**: `/captcha on|off` — new members must answer a simple math
  button-captcha before they can send messages, or they're auto-removed

Run `/help` in a chat with the bot for the full command list.

## Setup

1. **Get a bot token.** Message [@BotFather](https://t.me/BotFather) on
   Telegram, run `/newbot`, and follow the prompts to name your bot (you can
   call it "Vybe Manager") and pick a `@username` (must end in `bot`, e.g.
   `@VybeManagerBot`). BotFather will give you a token that looks like
   `123456789:AAH...`.

2. **Get your numeric Telegram user ID.** Message
   [@userinfobot](https://t.me/userinfobot) and it will reply with your ID.
   This becomes the bot's "owner" (always has full admin rights everywhere
   the bot runs, for emergencies).

3. **Install dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

4. **Configure.** Copy `.env.example` to `.env` and fill in the values:

   ```bash
   cp .env.example .env
   ```

   ```
   BOT_TOKEN=123456789:AAH-your-real-token-here
   OWNER_ID=your-numeric-telegram-id
   SUDO_USERS=                 # optional extra numeric ids, comma separated
   DATABASE_URL=sqlite:///vybe.db
   BOT_NAME=Vybe Manager
   ```

5. **Run it:**

   ```bash
   python main.py
   ```

   You should see `Vybe Manager starting...` in the logs. The bot is now
   polling Telegram for updates.

6. **Add it to a group.** Search for your bot's `@username` in Telegram, add
   it to your group, then open the group's admin list and promote it to
   admin with at least: ban users, delete messages, pin messages, and (if
   you'll use `/promote`) add new admins. Without admin rights, moderation
   commands will fail — the bot will tell you this if it notices.

## Project layout

```
main.py                   entry point — wires up all the command/message handlers
vybe/
  config.py                reads .env / environment variables
  database.py               SQLAlchemy engine/session + fetch-or-create helpers
  models.py                 ORM models (chats, users, warns, notes, filters, feds, ...)
  modules/
    helpers.py               permission checks, target-user resolution, formatting
    admin.py                 ban/mute/warn/promote/purge/pin etc.
    locks.py                 message-type locks + antiflood
    welcome.py               welcome/goodbye messages + rules
    notes.py                 saved notes (#notename)
    filters.py               keyword auto-replies + word blocklist
    federations.py           shared ban lists across groups
    captcha.py                join captcha
    basic.py                  /start /help /id /info + warn-limit settings
```

## Notes & next steps

- Data is stored in a local SQLite file (`vybe.db`) by default. For a larger
  deployment across many groups, set `DATABASE_URL` to a PostgreSQL
  connection string instead (e.g.
  `postgresql+psycopg2://user:pass@host:5432/vybe`) and
  `pip install psycopg2-binary`.
- The bot uses long-polling (`run_polling`), which is the simplest way to run
  it — on your own machine, a small VPS, or inside a `screen`/`tmux` session
  or a process manager like `systemd` or `pm2` so it keeps running. Webhooks
  are possible too but add deployment complexity not needed for most groups.
- A few things Rose also has that aren't built yet, if you want to extend
  this further: per-chat language packs, AFK status, a web dashboard, and a
  Cyrillic/CAPTCHA-for-spam-script flagging feature. The module layout above
  is designed to make adding a new one straightforward — add a model if it
  needs storage, a module file with its handlers, then register the handlers
  in `main.py`.
