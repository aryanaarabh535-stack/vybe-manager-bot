"""
SQLAlchemy ORM models backing every module of Vybe Manager.
"""
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


class Chat(Base):
    """A Telegram group/supergroup Vybe Manager is active in."""
    __tablename__ = "chats"

    chat_id = Column(BigInteger, primary_key=True)
    title = Column(String(255), default="")

    # welcome / goodbye
    welcome_enabled = Column(Boolean, default=True)
    welcome_text = Column(Text, default="Hey {mention}, welcome to {chatname}!")
    goodbye_enabled = Column(Boolean, default=False)
    goodbye_text = Column(Text, default="{first} has left the group.")
    clean_welcome = Column(Boolean, default=False)
    last_welcome_msg_id = Column(BigInteger, nullable=True)

    # rules
    rules_text = Column(Text, default="")

    # locks, stored as comma separated list of lock types, e.g. "url,sticker,forward"
    locks = Column(Text, default="")

    # antiflood
    flood_limit = Column(Integer, default=5)
    flood_window_seconds = Column(Integer, default=10)
    flood_action = Column(String(20), default="mute")  # mute/kick/ban

    # warns
    warn_limit = Column(Integer, default=3)
    warn_action = Column(String(20), default="ban")  # mute/kick/ban

    # captcha
    captcha_enabled = Column(Boolean, default=False)
    captcha_timeout_seconds = Column(Integer, default=180)
    captcha_kick_on_fail = Column(Boolean, default=True)
    captcha_max_attempts = Column(Integer, default=3)

    # warn expiration: 0 = warns never expire
    warn_expire_hours = Column(Integer, default=0)

    # admin action log channel for this chat (nullable = disabled)
    log_chat_id = Column(BigInteger, nullable=True)

    # user reports: "all" (any member can /report), "admin" (admins only), "off"
    report_mode = Column(String(20), default="all")

    # antiraid
    antiraid_enabled = Column(Boolean, default=False)
    raid_threshold = Column(Integer, default=8)       # joins...
    raid_window_seconds = Column(Integer, default=30)  # ...within this many seconds triggers raid mode
    raid_action = Column(String(20), default="mute")   # mute/kick/ban applied to joiners while raid mode is active
    raid_mode_until = Column(DateTime, nullable=True)   # raid mode active while now < this

    # command disabling: whether a disabled command's invocation is silently
    # deleted (True) or just ignored in place (False)
    disabled_delete = Column(Boolean, default=False)

    # federation this chat is subscribed to (nullable)
    fed_id = Column(String(64), ForeignKey("federations.fed_id"), nullable=True)

    created_at = Column(DateTime, default=utcnow)

    notes = relationship("Note", back_populates="chat", cascade="all, delete-orphan")
    filters = relationship("Filter", back_populates="chat", cascade="all, delete-orphan")
    warns = relationship("Warn", back_populates="chat", cascade="all, delete-orphan")
    blocklist_items = relationship("BlocklistItem", back_populates="chat", cascade="all, delete-orphan")


class User(Base):
    """Minimal user cache, so we can @mention / look people up by username later."""
    __tablename__ = "users"

    user_id = Column(BigInteger, primary_key=True)
    username = Column(String(255), nullable=True, index=True)
    first_name = Column(String(255), default="")
    last_name = Column(String(255), default="")
    last_seen = Column(DateTime, default=utcnow, onupdate=utcnow)


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (UniqueConstraint("chat_id", "name", name="uq_note_chat_name"),)

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, ForeignKey("chats.chat_id"))
    name = Column(String(255), index=True)
    text = Column(Text, default="")
    file_id = Column(String(255), nullable=True)
    file_type = Column(String(32), nullable=True)  # photo/video/document/sticker/animation
    buttons_json = Column(Text, nullable=True)   # JSON list of [button_text, url]
    aliases = Column(Text, default="")            # comma-separated alternate names
    is_private = Column(Boolean, default=False)   # deliver via DM instead of in-chat
    protect_content = Column(Boolean, default=False)  # disallow forwarding/saving
    created_at = Column(DateTime, default=utcnow)

    chat = relationship("Chat", back_populates="notes")


class Filter(Base):
    __tablename__ = "filters"
    __table_args__ = (UniqueConstraint("chat_id", "keyword", name="uq_filter_chat_keyword"),)

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, ForeignKey("chats.chat_id"))
    keyword = Column(String(255), index=True)
    reply_text = Column(Text, default="")
    file_id = Column(String(255), nullable=True)
    file_type = Column(String(32), nullable=True)
    buttons_json = Column(Text, nullable=True)        # JSON list of [button_text, url]
    match_mode = Column(String(16), default="keyword")  # keyword/exact/prefix/phrase
    hits = Column(Integer, default=0)                  # usage counter

    chat = relationship("Chat", back_populates="filters")


class Warn(Base):
    __tablename__ = "warns"

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, ForeignKey("chats.chat_id"))
    user_id = Column(BigInteger, index=True)
    reason = Column(Text, default="")
    warned_by = Column(BigInteger, nullable=True)
    silent = Column(Boolean, default=False)
    expires_at = Column(DateTime, nullable=True)  # null = never expires
    created_at = Column(DateTime, default=utcnow)

    chat = relationship("Chat", back_populates="warns")


class BlocklistItem(Base):
    __tablename__ = "blocklist_items"
    __table_args__ = (UniqueConstraint("chat_id", "trigger", name="uq_blocklist_chat_trigger"),)

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, ForeignKey("chats.chat_id"))
    trigger = Column(String(255), index=True)

    chat = relationship("Chat", back_populates="blocklist_items")


class Federation(Base):
    __tablename__ = "federations"

    fed_id = Column(String(64), primary_key=True)  # uuid4 hex
    name = Column(String(255))
    owner_id = Column(BigInteger)
    created_at = Column(DateTime, default=utcnow)

    admins = relationship("FedAdmin", back_populates="federation", cascade="all, delete-orphan")
    bans = relationship("FedBan", back_populates="federation", cascade="all, delete-orphan")


class FedAdmin(Base):
    __tablename__ = "fed_admins"
    __table_args__ = (UniqueConstraint("fed_id", "user_id", name="uq_fedadmin"),)

    id = Column(Integer, primary_key=True)
    fed_id = Column(String(64), ForeignKey("federations.fed_id"))
    user_id = Column(BigInteger)

    federation = relationship("Federation", back_populates="admins")


class FedBan(Base):
    __tablename__ = "fed_bans"
    __table_args__ = (UniqueConstraint("fed_id", "user_id", name="uq_fedban"),)

    id = Column(Integer, primary_key=True)
    fed_id = Column(String(64), ForeignKey("federations.fed_id"))
    user_id = Column(BigInteger, index=True)
    reason = Column(Text, default="")
    banned_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    federation = relationship("Federation", back_populates="bans")


class PendingCaptcha(Base):
    """Tracks a new member who must solve a captcha before they can talk."""
    __tablename__ = "pending_captchas"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_pending_captcha"),)

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    correct_answer = Column(String(16))
    join_msg_id = Column(BigInteger, nullable=True)   # the captcha prompt message, to delete later
    service_msg_id = Column(BigInteger, nullable=True)  # the "X joined" service message, to delete later
    attempts = Column(Integer, default=0)
    expires_at = Column(DateTime)
    created_at = Column(DateTime, default=utcnow)


class AfkStatus(Base):
    """A user's AFK status. Global across every chat, like Rose's /afk."""
    __tablename__ = "afk_status"

    user_id = Column(BigInteger, primary_key=True)
    reason = Column(Text, default="")
    since = Column(DateTime, default=utcnow)


class AdminActionLog(Base):
    """One row per logged moderation event, mirrored to the chat's log channel."""
    __tablename__ = "admin_action_logs"

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, index=True)
    action = Column(String(32))             # ban/unban/kick/mute/unmute/warn/promote/demote/lock/unlock/captcha_fail/...
    actor_id = Column(BigInteger, nullable=True)   # who performed it (nullable for automated actions)
    target_id = Column(BigInteger, nullable=True)  # who it was done to
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, index=True)
    reported_user_id = Column(BigInteger)
    reporter_id = Column(BigInteger)
    message_id = Column(BigInteger, nullable=True)
    status = Column(String(16), default="open")  # open/dismissed
    created_at = Column(DateTime, default=utcnow)


class Connection(Base):
    """A user's currently-active private-chat connection to one group they admin."""
    __tablename__ = "connections"

    user_id = Column(BigInteger, primary_key=True)
    chat_id = Column(BigInteger)
    connected_at = Column(DateTime, default=utcnow)


class DisabledCommand(Base):
    __tablename__ = "disabled_commands"
    __table_args__ = (UniqueConstraint("chat_id", "command", name="uq_disabled_cmd"),)

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, index=True)
    command = Column(String(64))
    delete_on_use = Column(Boolean, default=False)  # /disabledel: silently delete instead of ignoring


class ScheduledMessage(Base):
    __tablename__ = "scheduled_messages"

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, index=True)
    text = Column(Text, default="")
    created_by = Column(BigInteger, nullable=True)
    run_at = Column(DateTime)                     # next (or only) run time, UTC
    recurrence = Column(String(16), default="none")  # none/daily/weekly
    active = Column(Boolean, default=True)
    last_run_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)


class AllowlistItem(Base):
    """URLs/domains exempt from the 'url' lock."""
    __tablename__ = "allowlist_items"
    __table_args__ = (UniqueConstraint("chat_id", "pattern", name="uq_allowlist_chat_pattern"),)

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, index=True)
    pattern = Column(String(255))
