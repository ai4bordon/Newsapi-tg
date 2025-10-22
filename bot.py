import logging
import os
import re
import time
from typing import Any, Callable, Dict, List, Tuple

import requests
import telebot
from telebot import types
from dotenv import load_dotenv

# Загрузка переменных окружения из файла .env (если присутствует)
load_dotenv()

# Настройки окружения
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
NEWS_API_KEY = os.getenv("NEWSAPI_KEY")

if not BOT_TOKEN or not NEWS_API_KEY:
    raise RuntimeError(
        "Необходимо задать переменные окружения TELEGRAM_BOT_TOKEN и NEWSAPI_KEY перед запуском бота."
    )

# Настройка логирования
logger = logging.getLogger("news_bot")
logger.setLevel(logging.INFO)
logger.propagate = False

if not logger.handlers:
    file_handler = logging.FileHandler("logs.txt", mode="a", encoding="utf-8")
    console_handler = logging.StreamHandler()
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

# Константы и хранилища
CACHE_TTL_SECONDS = 600  # 10 минут
news_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
click_counters: Dict[Tuple[str, str], int] = {}
user_languages: Dict[int, str] = {}

# Настройки локализации
DEFAULT_LANGUAGE = "ru"
LANGUAGE_OPTIONS = {"ru": "🇷🇺 Русский", "en": "🇬🇧 English"}

MESSAGES: Dict[str, Dict[str, str]] = {
    "ru": {
        "select_language": "Выберите язык / Choose your language:",
        "topics_prompt": "Выберите тему новостей:",
        "help": (
            "Этот бот показывает новости по выбранным темам.\n"
            "➤ /start — выбор языка и тем\n"
            "➤ /help — подсказка\n"
            "Нажмите на тему, чтобы получить свежие статьи."
        ),
        "no_news": "Нет свежих новостей по этой теме.",
        "error": "Произошла ошибка при получении новостей. Попробуйте позже.",
        "fetching": "Ищу свежие новости по теме «{topic}»...",
        "articles_header": "Последние новости по теме «{topic}»:",
        "unknown_topic": "Не удалось определить тему. Выберите её из списка на клавиатуре.",
    },
    "en": {
        "select_language": "Choose your language:",
        "topics_prompt": "Pick a news topic:",
        "help": (
            "This bot shows the latest news by topic.\n"
            "➤ /start — pick language and topics\n"
            "➤ /help — quick manual\n"
            "Tap a topic to get the newest articles."
        ),
        "no_news": "No fresh news for this topic right now.",
        "error": "An error occurred while fetching news. Please try again later.",
        "fetching": 'Looking for fresh news about "{topic}"...',
        "articles_header": 'Latest news about "{topic}":',
        "unknown_topic": "I couldn't match this topic. Please choose one of the keyboard buttons.",
    },
}

TOPICS: List[Dict[str, str]] = [
    {"key": "technology", "ru": "Технологии", "en": "Technology"},
    {"key": "business", "ru": "Бизнес", "en": "Business"},
    {"key": "science", "ru": "Наука", "en": "Science"},
    {"key": "sports", "ru": "Спорт", "en": "Sports"},
    {"key": "health", "ru": "Здоровье", "en": "Health"},
]

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="Markdown")

# Регулярное выражение для экранирования Markdown
MARKDOWN_ESCAPE = re.compile(r"([_*\[\]()~`>#+=|{}.!\\-])")


def log_user(user_id: int, event: str, details: Dict[str, Any] | None = None) -> None:
    """Фиксирует ключевые действия пользователя в логах."""
    details_str = f" | {details}" if details else ""
    logger.info("user_id=%s | event=%s%s", user_id, event, details_str)


def get_language(user_id: int) -> str:
    """Возвращает язык пользователя или значение по умолчанию."""
    return user_languages.get(user_id, DEFAULT_LANGUAGE)


def cached_value(
    cache_storage: Dict[Tuple[str, str], Dict[str, Any]],
    key: Tuple[str, str],
    ttl: int,
    loader: Callable[[], Any],
) -> Any:
    """Простая обёртка для кэша с ограничением по времени."""
    now = time.time()
    entry = cache_storage.get(key)
    if entry and now - entry["timestamp"] < ttl:
        return entry["value"]

    value = loader()
    cache_storage[key] = {"timestamp": now, "value": value}
    return value


def trim_description(text: str) -> str:
    """Оставляет только первые несколько предложений в описании статьи."""
    if not text:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(sentences[:3]).strip()


def escape_markdown(text: str) -> str:
    """Экранирует служебные символы Markdown."""
    return MARKDOWN_ESCAPE.sub(r"\\\1", text) if text else ""


def get_news(topic_key: str, language: str) -> List[Dict[str, str]]:
    """Возвращает список новостей из NewsAPI с учётом кэша."""

    def fetch_articles() -> List[Dict[str, str]]:
        params = {
            "q": topic_key,
            "language": language,
            "pageSize": 3,
            "sortBy": "publishedAt",
            "apiKey": NEWS_API_KEY,
        }
        response = requests.get(
            "https://newsapi.org/v2/everything", params=params, timeout=10
        )
        response.raise_for_status()
        data = response.json()
        articles = data.get("articles", [])[:3]
        return [
            {
                "title": article.get("title", "No title"),
                "description": trim_description(article.get("description", "")),
                "url": article.get("url", ""),
            }
            for article in articles
        ]

    cache_key = (topic_key, language)
    return cached_value(news_cache, cache_key, CACHE_TTL_SECONDS, fetch_articles)


def build_topics_keyboard(language: str) -> types.ReplyKeyboardMarkup:
    """Создаёт клавиатуру тем с учётом языка пользователя."""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    buttons = [types.KeyboardButton(topic[language]) for topic in TOPICS]
    keyboard.add(*buttons)
    return keyboard


def resolve_topic(language: str, text: str) -> Dict[str, str] | None:
    """Возвращает описание темы по локализованному названию."""
    for topic in TOPICS:
        if topic[language] == text:
            return topic
    return None


@bot.message_handler(commands=["start"])
def handle_start(message: telebot.types.Message) -> None:
    """Обрабатывает команду /start и показывает выбор языка."""
    user_id = message.from_user.id
    user_languages[user_id] = DEFAULT_LANGUAGE
    log_user(user_id, "command", {"command": "/start"})

    markup = types.InlineKeyboardMarkup(row_width=2)
    for code, caption in LANGUAGE_OPTIONS.items():
        markup.add(
            types.InlineKeyboardButton(text=caption, callback_data=f"lang_{code}")
        )

    bot.send_message(
        message.chat.id,
        MESSAGES[DEFAULT_LANGUAGE]["select_language"],
        reply_markup=markup,
    )


@bot.message_handler(commands=["help"])
def handle_help(message: telebot.types.Message) -> None:
    """Обрабатывает команду /help в выбранном языке."""
    user_id = message.from_user.id
    language = get_language(user_id)
    log_user(user_id, "command", {"command": "/help"})
    bot.send_message(message.chat.id, MESSAGES[language]["help"])


@bot.callback_query_handler(func=lambda call: call.data.startswith("lang_"))
def handle_language_callback(call: telebot.types.CallbackQuery) -> None:
    """Сохраняет выбранный язык и показывает клавиатуру тем."""
    user_id = call.from_user.id
    language_code = call.data.split("_", maxsplit=1)[1]

    if language_code not in LANGUAGE_OPTIONS:
        logger.warning("Неизвестный код языка: %s", language_code)
        bot.answer_callback_query(call.id)
        return

    user_languages[user_id] = language_code
    log_user(user_id, "language_selected", {"language": language_code})
    bot.answer_callback_query(call.id)

    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id)
    except telebot.apihelper.ApiTelegramException:
        pass

    keyboard = build_topics_keyboard(language_code)
    bot.send_message(
        call.message.chat.id,
        MESSAGES[language_code]["topics_prompt"],
        reply_markup=keyboard,
    )


@bot.message_handler(
    func=lambda msg: bool(getattr(msg, "text", "")) and not msg.text.startswith("/")
)
def handle_topics(message: telebot.types.Message) -> None:
    """Обрабатывает выбор тем и отправляет статьи."""
    user_id = message.from_user.id
    language = get_language(user_id)
    topic = resolve_topic(language, message.text)

    if not topic:
        bot.reply_to(message, MESSAGES[language]["unknown_topic"])
        return

    topic_key = topic["key"]
    topic_label = topic[language]

    log_user(user_id, "topic_selected", {"topic": topic_key, "language": language})
    cache_key = (topic_key, language)
    click_counters[cache_key] = click_counters.get(cache_key, 0) + 1

    bot.send_message(
        message.chat.id, MESSAGES[language]["fetching"].format(topic=topic_label)
    )

    try:
        articles = get_news(topic_key, language)
    except requests.exceptions.RequestException:
        logger.exception(
            "Ошибка при запросе новостей: topic=%s language=%s", topic_key, language
        )
        bot.send_message(message.chat.id, MESSAGES[language]["error"])
        return
    except Exception:
        logger.exception(
            "Непредвиденная ошибка при обработке темы: topic=%s language=%s",
            topic_key,
            language,
        )
        bot.send_message(message.chat.id, MESSAGES[language]["error"])
        return

    if not articles:
        bot.send_message(message.chat.id, MESSAGES[language]["no_news"])
        return

    lines = [MESSAGES[language]["articles_header"].format(topic=topic_label)]
    for index, article in enumerate(articles, start=1):
        title = escape_markdown(article["title"])
        description = escape_markdown(article["description"])
        url = article["url"]
        block = f"{index}. *{title}*\n{description}\n{url}".strip()
        lines.append(block)

    bot.send_message(
        message.chat.id,
        "\n\n".join(lines),
        disable_web_page_preview=False,
    )


if __name__ == "__main__":
    # Бесконечный опрос обновлений поддерживает постоянную работу бота
    logger.info("Бот запущен и ожидает входящие сообщения.")
    bot.infinity_polling(skip_pending=True)
