"""Персональная эко-печенька без хранения истории и изменений данных волонтёров."""
import csv
import logging
import random
from datetime import date

import config
from birthdays import days_until_birthday
from volunteers import normalize_vk, parse_birth_date, read_volunteers

BUTTON = "Потянуть эко-печеньку"
TEXTS = config.BASE_DIR / "predictions.txt"
HEADINGS = {
    "Обычные": "🍪 Твоя эко-печенька на сегодня",
    "Новый год": "🎄 Новогодняя эко-печенька",
    "День рождения": "🎂 С днём рождения! Сегодня у тебя особенная эко-печенька",
}
logger = logging.getLogger(__name__)


def read_predictions(path):
    groups = {key: [] for key in HEADINGS}
    current = None
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            current = groups.get(line[1:-1])
        elif current is not None and line and not line.startswith("#"):
            current.append(line)
    return groups


def is_birthday(vk, user_id, today):
    try:
        records = read_volunteers(config.VOLUNTEERS_FILE)
    except (OSError, UnicodeError, csv.Error):
        logger.warning("Не удалось прочитать список волонтёров для печеньки.")
        return False
    domains = set()
    for row in records:
        identity = normalize_vk(row.get("vk"))
        if not identity:
            continue
        try:
            born = parse_birth_date(row.get("др"))
        except ValueError:
            continue
        if not born or days_until_birthday(born, today) != 0:
            continue
        if identity == f"id{user_id}":
            return True
        if not (identity.startswith("id") and identity[2:].isdigit()):
            domains.add(identity)
    if not domains:
        return False
    # Запрашиваем только короткое имя самого отправителя, если оно нужно сегодня.
    try:
        profile = vk.users.get(user_ids=user_id, fields="domain")[0]
        return normalize_vk(profile.get("domain")) in domains
    except Exception:
        logger.warning("Не удалось сопоставить короткое имя VK для печеньки.")
        return False


def cookie_message(vk, user_id, today=None):
    today = today or date.today()
    try:
        groups = read_predictions(TEXTS)
    except (OSError, UnicodeError):
        logger.warning("Файл предсказаний недоступен.")
        return "🍪 Печеньки ещё в духовке. Загляни чуть позже!"
    if is_birthday(vk, user_id, today):
        kind = "День рождения"
    elif (today.month == 12 and today.day >= 25) or (today.month == 1 and today.day <= 8):
        kind = "Новый год"
    else:
        kind = "Обычные"
    if not groups[kind]:
        kind = "Обычные"
    items = groups[kind]
    if not items:
        return "🍪 Печеньки ещё в духовке. Загляни чуть позже!"
    # Свой порядок для каждого человека. Ротация по дням, для именин — по годам.
    random.Random(f"{user_id}:{kind}").shuffle(items)
    index = today.year if kind == "День рождения" else today.toordinal()
    return f"{HEADINGS[kind]}\n\n{items[index % len(items)]}"
