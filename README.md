# NewsAPI Telegram Bot

Телеграм-бот на базе `pyTelegramBotAPI`, который показывает свежие новости по темам с учётом выбранного языка, кэша, логирования и счётчиков кликов.

## Запуск
- Создайте виртуальное окружение: `python -m venv venv`
- Активируйте окружение:
  - Windows: `venv\Scripts\activate`
  - Linux/macOS: `source venv/bin/activate`
- Скопируйте шаблон окружения: `cp .env.example .env` (или `copy .env.example .env` на Windows)
- Заполните `.env`, указав:
  - `TELEGRAM_BOT_TOKEN` — токен бота в Telegram
  - `NEWSAPI_KEY` — ключ доступа к [NewsAPI](https://newsapi.org/)
- Установите зависимости: `pip install -r requirements.txt`
- Запустите `python bot.py`

## Возможности
- `/start` — выбор языка и тем новостей.
- `/help` — краткая инструкция на выбранном языке.
- Клавиатура тем с локализованными подписями.
- Кэширование ответов NewsAPI на 10 минут.
- Подробное логирование событий (в консоль и `logs.txt`).
- Подсчёт кликов по темам для аналитики.

## Структура
- `bot.py` — основной код бота.
- `requirements.txt` — зависимости проекта.
- `.env.example` — шаблон переменных окружения.
- `logs.txt` — файл логов (игнорируется в Git).
