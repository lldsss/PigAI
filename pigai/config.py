import os
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv

ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max"]


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    openai_key: str
    allowed_user_ids: frozenset[int]
    model: str = "gpt-6.2-sol"
    reasoning_effort: ReasoningEffort = "medium"
    image_model: str = "gpt-image-2.6-flare"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        key = os.getenv("OPENAI_API_KEY", "").strip()
        raw_ids = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").strip()
        missing = [
            name for name, value in (
                ("TELEGRAM_BOT_TOKEN", token),
                ("OPENAI_API_KEY", key),
                ("TELEGRAM_ALLOWED_USER_IDS", raw_ids),
            )
            if not value
        ]
        if missing:
            raise ValueError(f"Укажите в .env: {', '.join(missing)}")

        parts = [part.strip() for part in raw_ids.split(",")]
        try:
            if not all(part.isascii() and part.isdecimal() for part in parts):
                raise ValueError
            allowed_ids = frozenset(int(part) for part in parts)
            if any(user_id <= 0 for user_id in allowed_ids):
                raise ValueError
        except ValueError:
            raise ValueError("TELEGRAM_ALLOWED_USER_IDS: укажите положительные ID через запятую.") from None

        return cls(telegram_token=token, openai_key=key, allowed_user_ids=allowed_ids)
