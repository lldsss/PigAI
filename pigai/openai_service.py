from base64 import b64decode, b64encode

from openai import AsyncOpenAI
from openai.types.responses import Response, ResponseInputContentParam, ResponseInputParam

from .artifacts import TABLE_FORMATS, ArtifactError, TableFile, TextFile
from .config import Settings
from .history import History

INSTRUCTIONS = (
    "Ты PigAI, помощник в Telegram. Отвечай на языке пользователя. "
    "Излагай понятно и оформляй ответ в Telegram Rich Markdown. Используй **жирный**, *курсив*, <u>подчёркивание</u>, "
    "~~зачёркивание~~, ||спойлеры||, заголовки и списки по смыслу. "
    "Многострочный код всегда помещай в отдельный блок с открывающей и закрывающей строкой из трёх обратных кавычек. "
    "Указывай язык сразу после открывающих кавычек, если он известен. Пример:\n```python\nprint('Привет')\n```\n"
    "Для коротких фрагментов используй одинарные обратные кавычки. "
    "Формулы LaTeX в строке обрамляй $...$, а отдельные формулы — $$...$$. "
    "Таблицы оформляй строками с вертикальными чертами, заголовком и строкой-разделителем из дефисов. "
    "Оставляй пустую строку перед таблицей и пиши не более 20 столбцов. "
    "При анализе изображения сообщай о неразборчивых или неуверенно распознанных деталях. "
    "В истории доступны текстовые результаты анализа. Если нужен новый осмотр прежнего фото, попроси прислать его снова."
)


def answer_text(response: Response, *, include_refusals: bool = True) -> str:
    answers = []
    for item in response.output:
        if item.type != "message" or getattr(item, "phase", None) not in (None, "final_answer"):
            continue
        for part in item.content:
            if part.type == "output_text":
                answers.append(part.text)
            elif include_refusals and part.type == "refusal":
                answers.append(part.refusal)
    return "\n".join(answers).strip()


class OpenAIService:
    def __init__(self, client: AsyncOpenAI, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    async def answer(self, history: History, prompt: str, image_url: str | None = None) -> tuple[str, bool]:
        messages: ResponseInputParam = []
        for user_text, bot_text in history:
            messages.append({"role": "user", "content": user_text})
            messages.append({"role": "assistant", "phase": "final_answer", "content": bot_text})
        content: list[ResponseInputContentParam] = [{"type": "input_text", "text": prompt}]
        if image_url is not None:
            content.append({"type": "input_image", "image_url": image_url, "detail": "high"})
        response = await self.client.responses.create(
            model=self.settings.model,
            reasoning={"effort": self.settings.reasoning_effort},
            instructions=INSTRUCTIONS,
            input=[*messages, {"role": "user", "content": content}],
            max_output_tokens=6000,
            store=False,
        )
        answer = answer_text(response)
        if not answer:
            raise ArtifactError("Ответ не получен. Попробуйте уточнить запрос.")
        return answer, response.status == "incomplete"

    async def image(self, prompt: str) -> bytes:
        response = await self.client.images.generate(
            model=self.settings.image_model,
            prompt=prompt,
            n=1,
            size="1024x1024",
            quality="medium",
            output_format="png",
            timeout=180,
        )
        if not response.data or not response.data[0].b64_json:
            raise ArtifactError("OpenAI не вернул изображение. Попробуйте изменить описание.")
        return b64decode(response.data[0].b64_json, validate=True)

    async def file(self, extension: str, prompt: str) -> TextFile | TableFile:
        schema = TableFile if extension in TABLE_FORMATS else TextFile
        if schema is TableFile:
            instructions = "Создай таблицу. Каждая строка содержит столько же ячеек, сколько заголовков."
        else:
            instructions = {
                "json": "Поле content должно содержать валидный JSON без обрамления Markdown.",
                "md": "Оформи содержимое в Markdown.",
            }.get(extension, "Используй обычный текст и разбей его на абзацы.")
        response = await self.client.responses.create(
            model=self.settings.model,
            reasoning={"effort": self.settings.reasoning_effort},
            instructions=(
                f"Подготовь содержимое файла формата {extension} на языке пользователя. "
                f"Предложи короткое имя файла. {instructions}"
            ),
            input=prompt,
            text={"format": {
                "type": "json_schema",
                "name": schema.__name__,
                "schema": schema.model_json_schema(),
                "strict": True,
            }},
            max_output_tokens=12000,
            store=False,
        )
        if response.status == "incomplete":
            raise ArtifactError("Файл получился слишком большим. Попробуйте сократить запрос.")
        content = answer_text(response, include_refusals=False)
        if not content:
            raise ArtifactError("OpenAI не подготовил содержимое файла. Попробуйте уточнить запрос.")
        return schema.model_validate_json(content)


def image_data_url(data: bytes | bytearray) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ArtifactError("Пришлите изображение в JPG, PNG или WEBP.")
    return f"data:{mime};base64,{b64encode(data).decode('ascii')}"
