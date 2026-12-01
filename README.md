# PennyWise

Telegram-бот для учёта личных финансов. Пользователь пишет о трате/доходе текстом или голосом в свободной форме — бот сам структурирует запись через LLM, заносит в базу и строит отчёты.

## Возможности

- AI-разбор сообщений — текст или голос в свободной форме превращается в сумму/категорию/тип операции (OpenRouter, модель Qwen3-VL; Groq как быстрый бэкенд для текста)
- Голосовой ввод — транскрибация через Groq Whisper; если он недоступен — HuggingFace Inference API (при заданном `HF_TOKEN`), затем локальный `faster-whisper`
- Категории и бюджеты — лимиты по категориям с уведомлением о превышении
- Регулярные платежи — повторяющиеся операции по расписанию
- Быстрые шаблоны — сохранённые операции в один тап
- Семейный бюджет — общая история трат на несколько участников
- Импорт выписок — CSV (Тинькофф, Сбер, универсальный формат) и PDF (Сбер, через `pdfplumber`)
- Экспорт — отчёты и графики (`matplotlib`), выгрузка в Excel
- Free / Premium — фримиум-лимиты (30 AI-запросов/мес, 3 голосовых, история за 3 месяца и т.д.), безлимит на Premium
- Мультивалютность — RUB, USD, EUR и ещё 9 валют
- Rate-limiting и мониторинг ошибок через Sentry

## Стек

- Python 3.13 (Docker-образ `python:3.13-slim`), aiogram 3
- SQLAlchemy 2.0 (async) + SQLite по умолчанию, PostgreSQL опционально (`aiosqlite` / `asyncpg`)
- Redis — FSM-хранилище и rate-limiting
- OpenRouter + Groq — LLM-разбор; Groq Whisper / HuggingFace / faster-whisper — голос
- matplotlib, openpyxl, pdfplumber
- Sentry SDK

## Быстрый старт

### 1. Переменные окружения

```bash
cp .env.example .env
```

| Переменная | Нужна | Зачем |
|---|---|---|
| `BOT_TOKEN` | да | токен от @BotFather |
| `GROQ_API_KEY` и/или `OPENROUTER_API_KEY` | да | AI-разбор операций, Groq ещё и голос |
| `ADMIN_ID` | для `/admin` | Telegram ID администратора |
| `REDIS_PASSWORD`, `REDIS_URL` | да | FSM-хранилище и rate-limit (без Redis бот не стартует) |
| `HF_TOKEN` | нет | запасная транскрибация через HuggingFace |
| `DATABASE_URL` | нет | по умолчанию SQLite `/app/data/data.db` (путь внутри контейнера) |
| `SENTRY_DSN` | нет | мониторинг ошибок |

### 2. Запуск через Docker

База — файл `./data.db` рядом с `docker-compose.yml`, он монтируется в контейнер. Если его нет, создайте пустой
файл заранее (`touch data.db`), иначе Docker создаст на его месте папку.

```bash
docker compose up -d --build
docker compose logs -f bot
```

### 3. Локальный запуск

Нужен Python 3.13 и Redis. Redis из `docker-compose.yml` живёт во внутренней сети без проброса порта, поэтому
для локального запуска поднимите отдельный. Путь к SQLite по умолчанию рассчитан на контейнер, поэтому локально
задайте его явно:

```bash
docker run -d --name pennywise-redis -p 6379:6379 redis:7-alpine
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
REDIS_URL=redis://localhost:6379 DATABASE_URL=sqlite+aiosqlite:///data.db python bot.py
```

## CI

GitHub Actions (`.github/workflows/ci.yml`) на каждый push и PR: установка зависимостей, `ruff check`
(только ошибки), `compileall`, проверка импорта и сборка Docker-образа. Деплоя и секретов в CI нет.

## Структура проекта

```
handlers/          # transaction, budget, family, recurring, templates,
                    # history, export, import_csv, premium, admin, settings...
services/
├── ai_parser.py    # разбор текста через OpenRouter/Groq
├── voice.py        # голос: Groq Whisper → HuggingFace → faster-whisper
├── limits.py        # фримиум-лимиты и подписка
├── csv_import.py    # импорт банковских выписок CSV
├── pdf_import.py     # импорт PDF-выписок (Сбер)
├── charts.py         # графики отчётов
├── scheduler.py       # регулярные платежи, напоминания
└── summary.py         # сводки
db/                 # SQLAlchemy модели и engine
keyboards/
utils/
```

## Лицензия

© 2026 Axiliyz. Все права защищены. Полный текст — в файле [LICENSE](LICENSE).

**Можно:** читать код, клонировать репозиторий, собирать, запускать и тестировать проект у себя для изучения или оценки навыков автора (например, при найме), а также менять локальную копию для этих целей.

**Нельзя без письменного разрешения автора:** использовать код полностью или частично в коммерческих продуктах, в продакшене или в своих проектах; распространять, публиковать и продавать код или его изменённые версии; выдавать код за свой.
