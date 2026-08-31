# PennyWise

Telegram-бот для учёта личных финансов. Пользователь пишет о трате/доходе текстом или голосом в свободной форме — бот сам структурирует запись через LLM, заносит в базу и строит отчёты.

## Возможности

- **AI-разбор сообщений** — текст или голос в свободной форме превращается в сумму/категорию/тип операции (OpenRouter, модель Qwen3-VL; Groq как быстрый бэкенд для текста)
- **Голосовой ввод** — транскрибация через Groq Whisper
- **Категории и бюджеты** — лимиты по категориям с уведомлением о превышении
- **Регулярные платежи** — повторяющиеся операции по расписанию
- **Быстрые шаблоны** — сохранённые операции в один тап
- **Семейный бюджет** — общая история трат на несколько участников
- **Импорт выписок** — CSV (Тинькофф, Сбер, универсальный формат) и PDF (Сбер, через `pdfplumber`)
- **Экспорт** — отчёты и графики (`matplotlib`), выгрузка в Excel
- **Free / Premium** — фримиум-лимиты (30 AI-запросов/мес, 3 голосовых, история за 3 месяца и т.д.), безлимит на Premium
- **Мультивалютность** — RUB, USD, EUR и ещё 9 валют
- Rate-limiting и мониторинг ошибок через Sentry

## Стек

- Python 3.11+, aiogram 3
- SQLAlchemy 2.0 (async) + SQLite/PostgreSQL (`aiosqlite` / `asyncpg`)
- Redis — FSM-хранилище и rate-limiting
- OpenRouter + Groq — LLM-разбор и голосовая транскрибация (Whisper)
- matplotlib, openpyxl, pdfplumber
- Sentry SDK

## Быстрый старт

### 1. Переменные окружения

```bash
cp .env.example .env
```

Обязательные:
- `BOT_TOKEN` — токен от @BotFather
- `OPENROUTER_API_KEY` и/или `GROQ_API_KEY` — для AI-разбора и голоса
- `REDIS_URL` — по умолчанию `redis://localhost:6379`
- `ADMIN_ID` — Telegram ID администратора

### 2. Запуск через Docker

```bash
docker-compose up -d
```

### 3. Локальный запуск

```bash
pip install -r requirements.txt
python bot.py
```

## Структура проекта

```
handlers/          # transaction, budget, family, recurring, templates,
                    # history, export, import_csv, premium, admin, settings...
services/
├── ai_parser.py    # разбор текста через OpenRouter/Groq
├── voice.py        # транскрибация голоса (Groq Whisper)
├── limits.py        # фримиум-лимиты и подписка
├── csv_import.py    # импорт банковских выписок CSV
├── pdf_import.py     # импорт PDF-выписок (Сбер)
├── charts.py         # графики отчётов
└── scheduler.py       # регулярные платежи, напоминания
db/                 # SQLAlchemy модели и engine
keyboards/
utils/
```

## Лицензия

Private project
