import logging

from openai import AsyncOpenAI
from telegram import Update
from telegram.error import TelegramError

from .bot import build_application
from .config import Settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    try:
        settings = Settings.from_env()
    except ValueError as error:
        raise SystemExit(str(error)) from None

    client = AsyncOpenAI(api_key=settings.openai_key, timeout=90, max_retries=1)
    app = build_application(settings, client)
    try:
        app.run_polling(allowed_updates=[Update.MESSAGE])
    except TelegramError as error:
        raise SystemExit(f"Не удалось подключить PigAI к Telegram ({type(error).__name__}).") from None


if __name__ == "__main__":
    main()
