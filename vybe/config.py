"""
Central configuration for Vybe Manager.
Loads everything from environment variables / a .env file so no secrets
ever need to be hardcoded into the source.
"""
import os
from dotenv import load_dotenv

load_dotenv()


def _parse_id_list(raw: str) -> set[int]:
    ids = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_NAME = os.getenv("BOT_NAME", "Vybe Manager")

OWNER_ID = int(os.getenv("OWNER_ID", "0") or 0)
SUDO_USERS = _parse_id_list(os.getenv("SUDO_USERS", "")) | {OWNER_ID}

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///vybe.db")

# ---- Tunables ----
DEFAULT_FLOOD_LIMIT = 5          # messages
DEFAULT_FLOOD_WINDOW_SECONDS = 10
DEFAULT_WARN_LIMIT = 3
DEFAULT_CAPTCHA_TIMEOUT_SECONDS = 180

if not BOT_TOKEN:
    raise RuntimeError(
        "BOT_TOKEN is not set. Copy .env.example to .env and fill in your bot token."
    )
