# 🐷 PigAI

Telegram-бот на Python и OpenAI API. Отвечает в личных чатах, описывает фото и читает видимый на них текст, генерирует изображения, документы и таблицы.

| Что отправить | Результат |
| --- | --- |
| `Как приготовить ризотто?` | Текстовый ответ с учётом предыдущих сообщений |
| Фото с подписью `Перепиши текст с вывески` | Ответ на вопрос по изображению |
| `/image акварельная свинка на Луне` | Изображение |
| `/file pdf план поездки в Казань на выходные` | PDF-документ |
| `/file xlsx семейный бюджет на месяц` | Таблица Excel |
| `/reset` | Очистка контекста переписки |
| `/id` | Твой Telegram ID |

Поддерживаемые форматы файлов для `/file` — TXT, Markdown (`md`), JSON, CSV, XLSX, DOCX и PDF. Для анализа подходят обычные фото Telegram и изображения JPG, PNG и WEBP до 15 МБ, отправленные как файл. Подпись к фото задаёт вопрос для анализа. Бот обрабатывает каждое фото отдельно.

## Запуск

Нужны Python 3.10+, токен бота от [@BotFather](https://t.me/BotFather) и [API-ключ OpenAI](https://platform.openai.com/api-keys) из проекта с доступом к выбранным моделям. В BotFather команда `/newbot` создаёт бота. Для отображаемого имени можно указать `PigAI`.

```bash
git clone https://github.com/lldsss/PigAI.git
cd PigAI
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

На Windows PowerShell для активации используй `.venv\Scripts\Activate.ps1`, а для копирования — `Copy-Item .env.example .env`.

Заполни `TELEGRAM_BOT_TOKEN` и `OPENAI_API_KEY` в `.env`, затем запусти бота:

```bash
python -m pigai
```

Открой бота в Telegram и отправь `/start`. Процесс получает сообщения через long polling и должен оставаться запущенным. Запускай один экземпляр на токен.

## Настройки

| Переменная | Значение по умолчанию |
| --- | --- |
| `OPENAI_MODEL` | `gpt-6.2-sol` для диалога, анализа фото и содержимого файлов |
| `OPENAI_REASONING_EFFORT` | `medium` |
| `OPENAI_IMAGE_MODEL` | `gpt-image-2.6-flare` для `/image` |
| `TELEGRAM_ALLOWED_USER_IDS` | Пустое значение разрешает запросы от любого пользователя в личном чате. Для личного бота укажи Telegram ID через запятую. `/id` доступна всем |
| `PDF_FONT_PATH` | Бот ищет DejaVu Sans или Arial в стандартных каталогах. Если шрифт отсутствует, укажи путь к TTF-файлу с нужным набором символов. В Debian и Ubuntu DejaVu Sans входит в пакет `fonts-dejavu-core` |

Бот хранит последние шесть пар сообщений диалога в памяти процесса. Тексты и фотографии из запросов передаются в OpenAI API. `.env` исключён из Git.
