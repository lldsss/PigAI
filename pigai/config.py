import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from dotenv import load_dotenv

ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max"]


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    openai_key: str
    model: str = "gpt-6.2-sol"
    reasoning_effort: ReasoningEffort = "medium"
    image_model: str = "gpt-image-2.6-flare"
    allowed_user_ids: frozenset[int] = frozenset()
    pdf_font_path: Path | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        key = os.getenv("OPENAI_API_KEY", "").strip()
        missing = [
            name for name, value in (("TELEGRAM_BOT_TOKEN", token), ("OPENAI_API_KEY", key))
            if not value
        ]
        if missing:
            raise ValueError(f"Укажите в .env: {', '.join(missing)}")

        effort = os.getenv("OPENAI_REASONING_EFFORT", "medium").strip().lower()
        if effort not in {"low", "medium", "high", "xhigh", "max"}:
            raise ValueError("OPENAI_REASONING_EFFORT: low, medium, high, xhigh или max.")

        raw_ids = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").strip()
        try:
            allowed_ids = frozenset(int(part.strip()) for part in raw_ids.split(",")) if raw_ids else frozenset()
            if any(user_id <= 0 for user_id in allowed_ids):
                raise ValueError
        except ValueError:
            raise ValueError("TELEGRAM_ALLOWED_USER_IDS: укажите положительные ID через запятую.") from None

        font = os.getenv("PDF_FONT_PATH", "").strip()
        return cls(
            telegram_token=token,
            openai_key=key,
            model=os.getenv("OPENAI_MODEL", "").strip() or "gpt-6.2-sol",
            reasoning_effort=cast(ReasoningEffort, effort),
            image_model=os.getenv("OPENAI_IMAGE_MODEL", "").strip() or "gpt-image-2.6-flare",
            allowed_user_ids=allowed_ids,
            pdf_font_path=Path(font).expanduser() if font else None,
        )
