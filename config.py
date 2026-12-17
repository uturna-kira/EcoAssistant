"""Настройки EcoAssistant. Секреты читаются только из окружения / .env."""
import logging
import os
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

VERSION = "2.0"
WEIGHTS_FILE = BASE_DIR / "weights.csv"
VOLUNTEERS_FILE = BASE_DIR / "volunteers.csv"
PHOTOS_DIR = BASE_DIR / "photos"
BIRTHDAY_STATE_FILE = BASE_DIR / "birthday_state.json"
REPO_URL = "https://github.com/uturna-kira/EcoAssistant"
DOCS_URL = f"{REPO_URL}/blob/main/{quote('Описание.md')}"


class ConfigError(ValueError):
    """Понятная ошибка в .env, показывается при запуске бота."""


_CONFIG_ERRORS = {}


def _error(name, message):
    _CONFIG_ERRORS.setdefault(name, message)


def _int_env(name, default):
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        _error(name, f"{name} должно быть целым числом, сейчас {raw!r}.")
        return default


def _ids_env(name):
    result = []
    for part in os.getenv(name, "").split(","):
        token = part.strip()
        if not token:
            continue
        try:
            value = int(token)
        except ValueError:
            _error(name, f"{name}: {token!r} — ожидался положительный числовой VK ID через запятую.")
            continue
        if value > 0:
            result.append(value)
        else:
            _error(name, f"{name}: {token!r} — ожидался положительный числовой VK ID через запятую.")
    return result


VK_TOKEN = os.getenv("VK_TOKEN", "").strip()
GROUP_ID = _int_env("GROUP_ID", 0)
ALLOWED_USERS = _ids_env("ALLOWED_USERS")
COORDINATORS = _ids_env("COORDINATORS")
BONUS_USERS = _ids_env("BONUS_USERS")
WEB_PORT = _int_env("WEB_PORT", 8000)
WEB_TOKEN = os.getenv("WEB_TOKEN", "").strip()
WEB_URL = (os.getenv("WEB_URL", "").strip() or f"http://127.0.0.1:{WEB_PORT}").rstrip("/")
BIRTHDAY_CHAT_ID = _int_env("BIRTHDAY_CHAT_ID", 0)
BIRTHDAY_HOUR = _int_env("BIRTHDAY_HOUR", 9)


def validate_config():
    """Проверить обязательные настройки; при ошибках бросить ConfigError."""
    errors = dict(_CONFIG_ERRORS)
    if not VK_TOKEN or VK_TOKEN == "your_vk_token_here":
        errors.setdefault("VK_TOKEN", "VK_TOKEN не задан (или остался пример из .env.example).")
    if GROUP_ID <= 0:
        errors.setdefault("GROUP_ID", "GROUP_ID должен быть положительным числом.")
    if not ALLOWED_USERS:
        errors.setdefault("ALLOWED_USERS", "ALLOWED_USERS пуст: укажите хотя бы один VK ID.")
    if not 1 <= WEB_PORT <= 65535:
        errors.setdefault("WEB_PORT", "WEB_PORT должен быть в диапазоне 1..65535.")
    if not 0 <= BIRTHDAY_HOUR <= 23:
        errors.setdefault("BIRTHDAY_HOUR", "BIRTHDAY_HOUR должен быть от 0 до 23.")
    if BIRTHDAY_CHAT_ID < 0:
        errors.setdefault("BIRTHDAY_CHAT_ID", "BIRTHDAY_CHAT_ID не может быть отрицательным.")
    if not WEB_URL.startswith(("http://", "https://")):
        errors.setdefault("WEB_URL", "WEB_URL должен начинаться с http:// или https://.")
    if errors:
        raise ConfigError("Проверьте .env:\n- " + "\n- ".join(errors.values()))

    logger = logging.getLogger(__name__)
    if not COORDINATORS:
        logger.warning("COORDINATORS не задан: /totalsum будет недоступен.")
    else:
        not_allowed = sorted(set(COORDINATORS) - set(ALLOWED_USERS))
        if not_allowed:
            logger.warning("COORDINATORS вне ALLOWED_USERS (%s): эти ID не смогут пользоваться ботом.", not_allowed)
    if not BONUS_USERS:
        logger.warning("BONUS_USERS не задан: кнопка «Список на бонусы» и веб-страницы недоступны.")
    else:
        not_allowed = sorted(set(BONUS_USERS) - set(ALLOWED_USERS))
        if not_allowed:
            logger.warning("BONUS_USERS вне ALLOWED_USERS (%s): эти ID не смогут пользоваться ботом.", not_allowed)
    if not BIRTHDAY_CHAT_ID:
        logger.warning("BIRTHDAY_CHAT_ID не задан: поздравления в чат отключены.")
