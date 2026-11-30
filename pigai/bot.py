import asyncio
import logging
from collections.abc import Iterator

from openai import APIConnectionError, APIStatusError, AsyncOpenAI
from pydantic import ValidationError
from telegram import BotCommand, InputFile, Message, Update
from telegram.constants import ChatAction, MessageLimit
from telegram.error import BadRequest, TelegramError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from .artifacts import FORMATS, ArtifactError, TableFile, artifact_name, render_table, render_text, resolve_pdf_font
from .config import Settings
from .openai_service import OpenAIService, image_data_url

LOG = logging.getLogger(__name__)
PRIVATE_MESSAGE = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
IMAGE_LIMIT = 15 * 1024 * 1024
HISTORY_SIZE = 12

HELP = (
    "🐷 Я PigAI. Напиши вопрос или пришли фото с подписью.\n\n"
    "/image акварельная свинка на Луне — создать картинку\n"
    "/file pdf план поездки в Казань — создать файл\n"
    f"Форматы файлов: {', '.join(FORMATS)}.\n\n"
    "/reset — очистить контекст переписки\n"
    "/id — узнать свой Telegram ID"
)


def text_chunks(text: str) -> Iterator[str]:
    start = width = 0
    for index, char in enumerate(text):
        units = 2 if ord(char) > 0xFFFF else 1
        if width + units > MessageLimit.MAX_TEXT_LENGTH:
            yield text[start:index]
            start, width = index, 0
        width += units
    if start < len(text):
        yield text[start:]


async def reply_in_parts(message: Message, text: str) -> None:
    for part in text_chunks(text):
        await message.reply_text(part)


class PigAI:
    def __init__(self, ai: OpenAIService, settings: Settings):
        self.ai = ai
        self.settings = settings

    async def authorized(self, message: Message) -> bool:
        allowed = self.settings.allowed_user_ids
        if not allowed or (message.from_user and message.from_user.id in allowed):
            return True
        await message.reply_text("Доступ к PigAI ограничен. Узнать свой Telegram ID можно через /id.")
        return False

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(HELP)

    async def user_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(f"Твой Telegram ID: {update.effective_user.id}")

    async def reset(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self.authorized(update.message):
            return
        async with context.user_data.setdefault("chat_lock", asyncio.Lock()):
            context.user_data.pop("history", None)
            await update.message.reply_text("Контекст переписки очищен.")

    async def chat(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.message
        if not await self.authorized(message):
            return
        prompt = message.text.strip()
        if not prompt:
            return
        async with context.user_data.setdefault("chat_lock", asyncio.Lock()):
            await message.reply_chat_action(ChatAction.TYPING)
            history = context.user_data.get("history", [])
            answer = await self.ai.answer(history, prompt)
            await reply_in_parts(message, answer)
            context.user_data["history"] = [
                *history,
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": answer},
            ][-HISTORY_SIZE:]

    async def photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.message
        if not await self.authorized(message):
            return
        attachment = message.photo[-1] if message.photo else message.document
        if attachment.file_size is not None and attachment.file_size > IMAGE_LIMIT:
            raise ArtifactError("Изображение больше 15 МБ. Пришли версию меньшего размера.")
        await message.reply_chat_action(ChatAction.TYPING)
        try:
            telegram_file = await attachment.get_file()
        except BadRequest as error:
            if "file is too big" in str(error).lower():
                raise ArtifactError("Изображение больше 15 МБ. Пришли версию меньшего размера.") from None
            raise
        data = await telegram_file.download_as_bytearray()
        if len(data) > IMAGE_LIMIT:
            raise ArtifactError("Изображение больше 15 МБ. Пришли версию меньшего размера.")
        prompt = (message.caption or "").strip() or "Опиши, что на фото. Если видишь текст, перепиши его."
        answer = await self.ai.answer([], prompt, image_data_url(data))
        await reply_in_parts(message, answer)

    async def image(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.message
        if not await self.authorized(message):
            return
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.reply_text("Пример: /image акварельная свинка на Луне")
            return
        await message.reply_text("Рисую картинку…")
        image = await self.ai.image(parts[1])
        upload = InputFile(image, filename="pigai.png")
        if len(image) > 10_000_000:
            await message.reply_document(upload)
        else:
            await message.reply_photo(upload)

    async def file(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.message
        if not await self.authorized(message):
            return
        parts = message.text.split(maxsplit=2)
        extension = parts[1].lower().lstrip(".") if len(parts) > 1 else ""
        if extension not in FORMATS or len(parts) < 3:
            await message.reply_text(
                f"Пример: /file pdf план поездки в Казань\n\nФорматы: {', '.join(FORMATS)}."
            )
            return

        font = resolve_pdf_font(self.settings.pdf_font_path) if extension == "pdf" else None
        await message.reply_text("Готовлю файл…")
        result = await self.ai.file(extension, parts[2])
        if isinstance(result, TableFile):
            data = render_table(result, extension)
        else:
            data = render_text(result.content, extension, font)
        await message.reply_document(InputFile(data, filename=artifact_name(result.filename, extension)))

    async def unknown(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text("Не знаю такую команду. Список команд есть в /help.")


async def report_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error
    LOG.warning("Update failed (%s, status=%s)", type(error).__name__, getattr(error, "status_code", None))
    if isinstance(error, ArtifactError):
        text = str(error)
    elif isinstance(error, APIConnectionError):
        text = "OpenAI не отвечает. Попробуй ещё раз чуть позже."
    elif isinstance(error, APIStatusError) and error.status_code == 429:
        text = "OpenAI ограничил запросы. Попробуй позже или попроси администратора проверить лимиты API."
    elif isinstance(error, APIStatusError) and error.status_code in {401, 403, 404}:
        text = "Нет доступа к OpenAI или выбранной модели. Попроси администратора проверить настройки API."
    elif isinstance(error, APIStatusError) and error.code in {"content_policy_violation", "moderation_blocked"}:
        text = "OpenAI не смог выполнить этот запрос. Попробуй изменить формулировку."
    elif isinstance(error, ValidationError):
        text = "Ответ получился неполным. Попробуй сократить или уточнить запрос."
    else:
        text = "Не удалось обработать запрос. Попробуй ещё раз чуть позже."

    if isinstance(update, Update) and update.message:
        try:
            await update.message.reply_text(text)
        except TelegramError as telegram_error:
            LOG.warning("Could not send error reply (%s)", type(telegram_error).__name__)


def build_application(settings: Settings, client: AsyncOpenAI) -> Application:
    bot = PigAI(OpenAIService(client, settings), settings)

    async def configure_commands(app: Application) -> None:
        await app.bot.set_my_commands([
            BotCommand("start", "Открыть PigAI"),
            BotCommand("help", "Что умеет бот"),
            BotCommand("image", "Создать картинку"),
            BotCommand("file", "Создать файл"),
            BotCommand("reset", "Очистить контекст"),
            BotCommand("id", "Узнать свой Telegram ID"),
        ])

    async def close_client(app: Application) -> None:
        await client.close()

    app = (
        Application.builder()
        .token(settings.telegram_token)
        .concurrent_updates(8)
        .post_init(configure_commands)
        .post_shutdown(close_client)
        .build()
    )
    app.add_handler(CommandHandler(["start", "help"], bot.help, filters=PRIVATE_MESSAGE))
    app.add_handler(CommandHandler("id", bot.user_id, filters=PRIVATE_MESSAGE))
    app.add_handler(CommandHandler("reset", bot.reset, filters=PRIVATE_MESSAGE))
    app.add_handler(CommandHandler("image", bot.image, filters=PRIVATE_MESSAGE))
    app.add_handler(CommandHandler("file", bot.file, filters=PRIVATE_MESSAGE))
    app.add_handler(MessageHandler(PRIVATE_MESSAGE & filters.COMMAND, bot.unknown))
    app.add_handler(MessageHandler(PRIVATE_MESSAGE & (filters.PHOTO | filters.Document.IMAGE), bot.photo))
    app.add_handler(MessageHandler(PRIVATE_MESSAGE & filters.TEXT, bot.chat))
    app.add_error_handler(report_error)
    return app
