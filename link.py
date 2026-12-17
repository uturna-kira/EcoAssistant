# -*- coding: utf-8 -*-
"""Печать персональных ссылок на веб-страницы EcoAssistant (без бота).

Ссылка, которую присылает бот, — та же самая: она подписана HMAC от WEB_TOKEN.
Пользоваться:

    python link.py            — ссылки для всех id из BONUS_USERS (.env)
    python link.py 123456     — ссылки для указанного VK id (несколько через пробел)

Работает, если в .env задан WEB_TOKEN (если он пуст, бот генерирует новый при
каждом старте, и постоянные ссылки сделать нельзя).
"""
import sys

from config import BONUS_USERS, WEB_PORT, WEB_TOKEN, WEB_URL
from webapp import sign_user

PAGES = (("action", "action"), ("volunteers", "volunteers"))


def link(user_id, page, secret):
    """Персональная ссылка на страницу page для VK id user_id."""
    return "%s/%s?u=%s&sig=%s" % (WEB_URL.rstrip("/"), page, user_id, sign_user(user_id, secret))


def main(argv):
    if not WEB_TOKEN:
        print("WEB_TOKEN в .env пуст — задайте постоянную строку в .env, "
              "иначе ссылки, которые выдаёт бот, меняются после каждого перезапуска.")
        return 2
    ids = [int(x) for x in argv[1:]] if len(argv) > 1 else list(BONUS_USERS)
    if not ids:
        print("Нет id: укажите id аргументом (python link.py 123456) или заполните BONUS_USERS в .env.")
        return 2
    for user_id in ids:
        mark = "" if user_id in BONUS_USERS else "  (нет в BONUS_USERS — страница вернёт 403)"
        print("id %s%s" % (user_id, mark))
        for page, _ in PAGES:
            print("  ", link(user_id, page, WEB_TOKEN))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
