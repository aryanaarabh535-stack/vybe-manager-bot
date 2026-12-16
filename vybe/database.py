"""
Database engine/session setup, plus small helper functions used across
every module to fetch-or-create the rows they need.
"""
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from vybe.config import DATABASE_URL
from vybe.models import Base, Chat, User

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db():
    Base.metadata.create_all(engine)
    from vybe.migrate import run_migrations
    added = run_migrations(engine)
    if added:
        import logging
        logging.getLogger("vybe").info("Migrated schema, added columns: %s", ", ".join(added))


@contextmanager
def get_session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_or_create_chat(session, chat_id: int, title: str = "") -> Chat:
    chat = session.get(Chat, chat_id)
    if chat is None:
        chat = Chat(chat_id=chat_id, title=title)
        session.add(chat)
        session.flush()
    elif title and chat.title != title:
        chat.title = title
    return chat


def upsert_user(session, user_id: int, username: str | None, first_name: str, last_name: str | None) -> User:
    user = session.get(User, user_id)
    if user is None:
        user = User(user_id=user_id, username=username, first_name=first_name, last_name=last_name or "")
        session.add(user)
    else:
        user.username = username
        user.first_name = first_name
        user.last_name = last_name or ""
    return user


def parse_buttons_json(raw: str | None) -> list[tuple[str, str]]:
    """buttons_json is stored as a JSON list of [label, url] pairs."""
    import json
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return [(str(label), str(url)) for label, url in data]
    except Exception:
        return []


def dump_buttons_json(buttons: list[tuple[str, str]]) -> str | None:
    import json
    if not buttons:
        return None
    return json.dumps(buttons)
